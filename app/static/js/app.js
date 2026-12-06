/* 一元分式不等式分情况批阅台 —— 前端状态、动态表单与报告渲染。 */
'use strict';

/* ---------------- 示例数据 ---------------- */

const DEFAULT_STATE = {
  problem: {
    op: '>=',
    numerator: ['x-1', 'x-2', '', ''],
    denominator: ['x+1', 'x-3', '', ''],
  },
  branches: [
    { id: 'demo-b1', condition: 'x<=-1', mode: 'leaf', answer: 'x<=-1' },
    {
      id: 'demo-b2', condition: '-1<=x<=3', mode: 'parent',
      children: [
        { id: 'demo-c1', condition: '-1<x<1', answer: '∅' },
        { id: 'demo-c2', condition: '1<=x<=2', answer: '(1,2)' },
        { id: 'demo-c3', condition: '2<x<3', answer: '空集' },
      ],
    },
    { id: 'demo-b3', condition: 'x>3', mode: 'leaf', answer: 'x>=3' },
  ],
};

const CORRECT_STATE = {
  problem: {
    op: '>=',
    numerator: ['x-1', 'x-2', '', ''],
    denominator: ['x+1', 'x-3', '', ''],
  },
  branches: [
    { id: 'ok-b1', condition: 'x<=-1', mode: 'leaf', answer: 'x<-1' },
    {
      id: 'ok-b2', condition: '-1<x<3', mode: 'parent',
      children: [
        { id: 'ok-c1', condition: '-1<x<1', answer: '∅' },
        { id: 'ok-c2', condition: '1<=x<=2', answer: '[1,2]' },
        { id: 'ok-c3', condition: '2<x<3', answer: '∅' },
      ],
    },
    { id: 'ok-b3', condition: 'x>=3', mode: 'leaf', answer: 'x>3' },
  ],
};

const EMPTY_STATE = {
  problem: { op: '>=', numerator: ['', '', '', ''], denominator: ['', '', '', ''] },
  branches: [{ id: uid(), condition: '', mode: 'leaf', answer: '' }],
};

const OP_SYMBOL = { '>': '>', '<': '<', '>=': '≥', '<=': '≤' };
const STATUS_TEXT = {
  correct: '✓ 正确', missing: '漏解', extra: '增解', both: '漏解 + 增解', issue: '子支有问题',
};

const DRAFT_KEY = 'ineq_grader_draft_v1';
const REPORT_KEY = 'ineq_grader_last_report_v1';

let state = loadDraft() || clone(DEFAULT_STATE);
let lastReport = loadLastReport();
let draftTimer = null;

/* ---------------- 工具 ---------------- */

function uid() {
  return 'id-' + Math.random().toString(36).slice(2, 10);
}
function clone(obj) {
  return JSON.parse(JSON.stringify(obj));
}
function esc(s) {
  if (s === null || s === undefined) return '';
  return String(s).replace(/[&<>"']/g, (ch) => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
  }[ch]));
}
function $(sel, root = document) { return root.querySelector(sel); }
function $$(sel, root = document) { return Array.from(root.querySelectorAll(sel)); }

function loadDraft() {
  try {
    const s = JSON.parse(localStorage.getItem(DRAFT_KEY) || 'null');
    if (s && s.problem && Array.isArray(s.problem.numerator) &&
      Array.isArray(s.problem.denominator) && Array.isArray(s.branches) && s.branches.length) {
      return s;
    }
  } catch (e) { /* 忽略损坏的草稿 */ }
  return null;
}
function saveDraft() {
  try { localStorage.setItem(DRAFT_KEY, JSON.stringify(state)); } catch (e) { /* 存储不可用 */ }
}
function scheduleSaveDraft() {
  clearTimeout(draftTimer);
  draftTimer = setTimeout(saveDraft, 250);
}
function loadLastReport() {
  try { return JSON.parse(localStorage.getItem(REPORT_KEY) || 'null'); } catch (e) { return null; }
}
function saveLastReport(r) {
  try { localStorage.setItem(REPORT_KEY, JSON.stringify(r)); } catch (e) { /* 配额等 */ }
}

/* ---------------- 载荷组装 / 路径回写 ---------------- */

function buildPayload(s = state) {
  return {
    problem: {
      op: s.problem.op,
      numerator: s.problem.numerator.slice(0, 4),
      denominator: s.problem.denominator.slice(0, 4),
    },
    branches: s.branches.map((b) => {
      const out = { id: b.id, condition: b.condition || '' };
      if (b.mode === 'parent') {
        out.children = (b.children || []).map((c) => ({
          id: c.id, condition: c.condition || '', answer: c.answer || '',
        }));
      } else {
        out.answer = b.answer || '';
      }
      return out;
    }),
  };
}

function setByLoc(loc, value) {
  let m;
  if ((m = loc.match(/^problem\.(numerator|denominator)\[(\d+)]$/))) {
    state.problem[m[1]][Number(m[2])] = value;
    return;
  }
  if ((m = loc.match(/^branches\[(\d+)]\.(condition|answer)$/))) {
    state.branches[Number(m[1])][m[2]] = value;
    return;
  }
  if ((m = loc.match(/^branches\[(\d+)]\.children\[(\d+)]\.(condition|answer)$/))) {
    state.branches[Number(m[1])].children[Number(m[2])][m[3]] = value;
  }
}

function locLabel(loc) {
  let m;
  if (loc === 'payload') return '请求体';
  if (loc === 'server' || loc === 'network') return '服务';
  if (loc === 'problem.op') return '题面 · 比较符';
  if ((m = loc.match(/^problem\.(numerator|denominator)\[(\d+)]$/))) {
    return `题面 · ${m[1] === 'numerator' ? '分子' : '分母'}因式 ${Number(m[2]) + 1}`;
  }
  if ((m = loc.match(/^problem\.(numerator|denominator)$/))) {
    return `题面 · ${m[1] === 'numerator' ? '分子' : '分母'}`;
  }
  if ((m = loc.match(/^branches\[(\d+)]\.children\[(\d+)]\.(condition|answer)$/))) {
    return `第1层分支 ${Number(m[1]) + 1} · 第2层分支 ${Number(m[2]) + 1} · ${m[3] === 'condition' ? '条件' : '解集'}`;
  }
  if ((m = loc.match(/^branches\[(\d+)]\.(condition|answer)$/))) {
    return `第1层分支 ${Number(m[1]) + 1} · ${m[2] === 'condition' ? '条件' : '末支解集'}`;
  }
  if ((m = loc.match(/^branches\[(\d+)]\.children$/))) {
    return `第1层分支 ${Number(m[1]) + 1} · 第2层分支`;
  }
  if ((m = loc.match(/^branches\[(\d+)]$/))) return `第1层分支 ${Number(m[1]) + 1}`;
  if (loc === 'branches') return '分支列表';
  if (loc === 'problem') return '题面';
  return loc;
}

/* ---------------- 表单渲染 ---------------- */

function renderProblem() {
  $$('input[name="op"]').forEach((radio) => {
    radio.checked = radio.value === state.problem.op;
  });
  $('#numeratorRows').innerHTML = factorRowsHtml('numerator', 'N');
  $('#denominatorRows').innerHTML = factorRowsHtml('denominator', 'D');
  updateStatementPreview();
}

function factorRowsHtml(key, tagPrefix) {
  return state.problem[key].map((val, i) => `
    <div class="factor-input-wrap">
      <span class="row-tag">${tagPrefix}${i + 1}</span>
      <input type="text" class="txt" autocomplete="off" spellcheck="false"
        data-loc="problem.${key}[${i}]" data-field-role="factor"
        value="${esc(val)}" placeholder="如 x-1">
      <div class="field-error" data-error-for="problem.${key}[${i}]"></div>
    </div>`).join('');
}

function updateStatementPreview() {
  const sym = OP_SYMBOL[state.problem.op] || '?';
  const side = (arr) => {
    const parts = arr.map((raw) => (raw && raw.trim() ? `(${raw.trim()})` : '')).join('');
    return parts || '（未填写）';
  };
  $('#statementPreview').textContent =
    `(${side(state.problem.numerator)}) / (${side(state.problem.denominator)}) ${sym} 0`;
}

function renderEditor() {
  $('#branchEditor').innerHTML = state.branches.map((b, i) => branchCardHtml(b, i)).join('');
}

function conditionFieldHtml(loc, value, placeholder) {
  return `
    <div>
      <label class="field-label" for="inp-${loc.replace(/[^a-zA-Z0-9]/g, '_')}">区间条件<span class="req">*</span></label>
      <input type="text" class="txt" id="inp-${loc.replace(/[^a-zA-Z0-9]/g, '_')}"
        autocomplete="off" spellcheck="false" data-loc="${loc}"
        value="${esc(value || '')}" placeholder="${esc(placeholder || '如 x<-1 或 1≤x<2')}">
      <div class="field-error" data-error-for="${loc}"></div>
    </div>`;
}

function answerFieldHtml(loc, value) {
  return `
    <div>
      <label class="field-label">末支解集<span class="req">*</span></label>
      <input type="text" class="txt" autocomplete="off" spellcheck="false" data-loc="${loc}"
        value="${esc(value || '')}" placeholder="如 [1,2) ∪ {3}；无解填 ∅ 或 空集">
      <div class="field-error" data-error-for="${loc}"></div>
    </div>`;
}

function branchCardHtml(b, i) {
  const locCond = `branches[${i}].condition`;
  const head = `
    <div class="branch-head">
      <span class="branch-index">第 1 层分支 ${i + 1}</span>
      <div class="mode-switch" role="group" aria-label="分支类型">
        <button type="button" class="${b.mode === 'leaf' ? 'active' : ''}"
          data-action="set-mode" data-id="${esc(b.id)}" data-mode="leaf">末支</button>
        <button type="button" class="${b.mode === 'parent' ? 'active' : ''}"
          data-action="set-mode" data-id="${esc(b.id)}" data-mode="parent">父支（再分一层）</button>
      </div>
      <span class="spacer"></span>
      <button type="button" class="btn btn-danger-ghost" data-action="remove-top" data-id="${esc(b.id)}">删除该支</button>
    </div>`;
  let body = `<div class="branch-body">${conditionFieldHtml(locCond, b.condition)}`;
  if (b.mode === 'leaf') {
    body += answerFieldHtml(`branches[${i}].answer`, b.answer);
  } else {
    const children = (b.children || []).map((c, j) => childCardHtml(b, i, c, j)).join('');
    body += `
      <div class="child-list">${children}</div>
      <div class="child-toolbar">
        <button type="button" class="btn btn-secondary btn-mini" data-action="add-child" data-id="${esc(b.id)}">＋ 添加第 2 层分支</button>
      </div>`;
  }
  body += `</div>`;
  return `<article class="branch-card level1" data-branch-id="${esc(b.id)}">${head}${body}</article>`;
}

function childCardHtml(top, i, c, j) {
  return `
    <article class="branch-card level2" data-child-id="${esc(c.id)}">
      <div class="branch-head">
        <span class="branch-index">第 2 层分支 ${j + 1}</span>
        <span class="spacer"></span>
        <button type="button" class="btn btn-danger-ghost"
          data-action="remove-child" data-top-id="${esc(top.id)}" data-child-id="${esc(c.id)}">删除</button>
      </div>
      <div class="branch-body">
        ${conditionFieldHtml(`branches[${i}].children[${j}].condition`, c.condition, '如 -1<x<1')}
        ${answerFieldHtml(`branches[${i}].children[${j}].answer`, c.answer)}
      </div>
    </article>`;
}

/* ---------------- 错误展示（保留旧报告） ---------------- */

function clearFieldErrors() {
  $$('.input-error').forEach((el) => el.classList.remove('input-error'));
  $$('.field-error').forEach((el) => { el.textContent = ''; el.classList.remove('show'); });
  const pe = $('#problemError');
  pe.textContent = ''; pe.classList.remove('show');
  $('#errorPanel').hidden = true;
  $('#errorList').innerHTML = '';
}

function showErrors(errors) {
  clearFieldErrors();
  const panel = $('#errorPanel');
  const list = $('#errorList');
  list.innerHTML = errors.map((e, idx) => `
    <li data-error-idx="${idx}">
      <span class="error-loc-tag">${esc(locLabel(e.loc))}</span>
      <span>${esc(e.message)}</span>
      ${e.position !== null && e.position !== undefined ? `<span class="error-pos">（字符位置 ${Number(e.position) + 1}）</span>` : ''}
    </li>`).join('');
  panel.hidden = false;

  errors.forEach((e) => {
    const holder = document.querySelector(`.field-error[data-error-for="${cssAttr(e.loc)}"]`);
    if (holder) {
      holder.textContent = `${locLabel(e.loc)}：${e.message}` +
        (e.position !== null && e.position !== undefined ? `（位置 ${Number(e.position) + 1}）` : '');
      holder.classList.add('show');
    }
    const input = findInputByLoc(e.loc);
    if (input) input.classList.add('input-error');
  });

  if (errors.some((e) => e.loc === 'problem.op')) {
    const pe = $('#problemError');
    pe.textContent = '题面 · 比较符：' + errors.find((e) => e.loc === 'problem.op').message;
    pe.classList.add('show');
  }

  $$('#errorList li').forEach((li) => {
    li.addEventListener('click', () => {
      const e = errors[Number(li.dataset.errorIdx)];
      const input = findInputByLoc(e.loc);
      if (input) { input.focus(); input.scrollIntoView({ behavior: 'smooth', block: 'center' }); }
      else { panel.scrollIntoView({ behavior: 'smooth', block: 'center' }); }
    });
  });
}

function cssAttr(loc) {
  // data-error-for 的属性选择器值；loc 只含安全字符，仍做转义
  return loc.replace(/"/g, '\\"');
}
function findInputByLoc(loc) {
  return $$('input[data-loc]').find((el) => el.dataset.loc === loc) || null;
}

function setStatus(text, kind) {
  const el = $('#formStatus');
  el.textContent = text;
  el.className = 'form-status' + (kind ? ' ' + kind : '');
}

/* ---------------- 提交批阅 ---------------- */

async function submitGrade({ scroll = false } = {}) {
  clearFieldErrors();
  setStatus('正在用精确分数运算批阅…', '');
  const payload = buildPayload();
  let data;
  try {
    const resp = await fetch('/api/grade', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    data = await resp.json();
    if (!resp.ok || data.ok === false) {
      showErrors(data.errors || [{ loc: 'server', message: '服务器返回了无法识别的错误' }]);
      setStatus(`发现 ${(data.errors || []).length} 处录入问题，未生成新报告；上次报告保留在下方。`, 'err');
      return false;
    }
  } catch (err) {
    showErrors([{ loc: 'network', message: '无法连接 Flask 服务（' + err.message + '），请确认容器 / 服务已启动' }]);
    setStatus('网络错误，已保留上次报告。', 'err');
    return false;
  }
  lastReport = data;
  saveLastReport(data);
  renderReport(data);
  setStatus(`批阅完成 · 题面快照 #${data.problem_hash} · ${data.generated_at}`, 'ok');
  if (scroll) $('#reportArea').scrollIntoView({ behavior: 'smooth', block: 'start' });
  return true;
}

/* ---------------- 报告渲染 ---------------- */

function renderReport(r, { restored = false } = {}) {
  $('#reportPlaceholder').style.display = 'none';
  $('#reportContent').innerHTML = reportHtml(r, restored);
}

function reportHtml(r, restored) {
  const s = r.summary;
  const verdictClass = s.all_ok ? 'ok' : 'bad';
  const verdictText = s.all_ok
    ? `全部通过：${s.leaf_count} 个末支的录入解集与标准真解一致，整题与各父支均无未覆盖真解。`
    : `发现问题：${s.missing_leaf_count} 个末支含漏解，${s.extra_leaf_count} 个末支含增解；` +
      `父级覆盖检查发现 ${s.uncovered_region_count} 个未覆盖区域分量，` +
      `${s.denominator_violation_count} 个分母零点被录入解集。`;

  return `
  <div class="report-meta">
    <div class="report-title-row">
      <h2>批阅报告</h2>
      <span class="hash-chip" title="上下层全部结论均由这一份题面计算">题面快照 #${esc(r.problem_hash)}</span>
      <span class="report-time">${restored ? '已恢复上次成功报告 · ' : ''}生成于 ${esc(r.generated_at)}</span>
    </div>
    <div class="statement-preview" style="margin-top:12px">${esc(r.statement_text)}</div>
    <div class="verdict ${verdictClass}"><span class="dot"></span><span>${esc(verdictText)}</span></div>
    <div class="summary-chips">
      <span class="chip">第一层分支 <b>${s.top_branch_count}</b></span>
      <span class="chip">末支 <b>${s.leaf_count}</b></span>
      <span class="chip chip-ok">正确末支 <b>${s.correct_leaf_count}</b></span>
      <span class="chip ${s.missing_leaf_count ? 'chip-bad' : ''}">漏解末支 <b>${s.missing_leaf_count}</b></span>
      <span class="chip ${s.extra_leaf_count ? 'chip-warn' : ''}">增解末支 <b>${s.extra_leaf_count}</b></span>
      <span class="chip ${s.uncovered_region_count ? 'chip-bad' : ''}">未覆盖区域 <b>${s.uncovered_region_count}</b></span>
      <span class="chip ${s.denominator_violation_count ? 'chip-bad' : ''}">分母零点误入 <b>${s.denominator_violation_count}</b></span>
    </div>
  </div>

  <div class="report-block">
    <h3>题面真值与临界点 <span class="hash-chip">同一题面 #${esc(r.problem_hash)}</span></h3>
    ${setRow('排除分母零点后的真解 T', `<div class="set-value set-expected">${esc(r.truth.text)}</div>`)}
    ${setRow('定义域（去掉分母为零的点）', `<div class="set-value set-claim">${esc(r.domain.text)}</div>`)}
    <table class="crit-table">
      <thead><tr><th>临界点 x</th><th>类型</th><th>来源因式</th></tr></thead>
      <tbody>
        ${r.critical_points.map((c) => `
          <tr>
            <td style="font-family:var(--mono)">${esc(c.x)}${c.decimal && c.decimal !== c.x ? ` <span style="color:#93a0b8">≈${esc(c.decimal)}</span>` : ''}</td>
            <td>${c.denominator_zero
              ? '<span class="tag tag-denom">分母零点 · 恒排除</span>'
              : '<span class="tag tag-num">分子零点</span>'}</td>
            <td style="font-family:var(--mono);font-size:12px">
              ${c.numerator_factors.map((f) => 'N:' + esc(f.linear)).concat(c.denominator_factors.map((f) => 'D:' + esc(f.linear))).join('；')}
            </td>
          </tr>`).join('')}
      </tbody>
    </table>
  </div>

  <div class="report-block">
    <h3>整题覆盖检查 <span class="hint" style="margin:0">范围：整个实数轴</span></h3>
    ${coverageHtml(r.root_coverage)}
  </div>

  <div class="report-block">
    <h3>分支批阅明细（按各层条件交集）</h3>
    <div class="report-tree">
      ${r.tree.map((n, i) => nodeHtml(n, i + 1)).join('')}
    </div>
  </div>

  <div class="report-block">
    <details class="raw-json">
      <summary>查看本份报告的原始 JSON（便于核对 / 对接）</summary>
      <pre>${esc(JSON.stringify(r, null, 2))}</pre>
    </details>
  </div>`;
}

function setRow(label, innerHtml) {
  return `<div class="set-row"><div class="set-label">${label}</div><div>${innerHtml}</div></div>`;
}

function witnessCard(w) {
  const cls = w.reason === 'denominator_zero' ? 'w-denom'
    : (w.kind === 'missing' ? 'w-missing' : 'w-extra');
  const reasonCls = w.reason === 'denominator_zero' ? 'r-denom'
    : (w.kind === 'missing' ? 'r-missing' : 'r-extra');
  return `
    <div class="witness-card ${cls}">
      <div class="witness-x">x = ${esc(w.x)}
        ${w.decimal && w.decimal !== w.x ? `<span class="decimal">≈ ${esc(w.decimal)}</span>` : ''}
      </div>
      <div class="witness-reason ${reasonCls}">${esc(w.reason_label)}</div>
      <div class="witness-detail">${esc(w.detail)}</div>
    </div>`;
}

function diffHtml(block, kind) {
  const cls = block.set.empty ? 'set-value set-empty'
    : (kind === 'missing' ? 'set-value set-missing' : 'set-value set-extra');
  let html = `<div class="${cls}">${esc(block.set.text)}</div>`;
  if (block.singleton_points && block.singleton_points.length) {
    html += `<div class="endpoint-chips">${block.singleton_points
      .map((p) => `<span class="endpoint-chip ${kind}">漏掉/多出的端点 · ${esc(p)}</span>`).join('')}</div>`;
  }
  if (block.witnesses && block.witnesses.length) {
    html += `<div class="witness-list">${block.witnesses.map(witnessCard).join('')}</div>`;
    if (block.component_count > block.witnesses.length) {
      html += `<div class="witness-more">该差集共 ${block.component_count} 个连通分量，每个分量均应验算；此处展示前 ${block.witnesses.length} 个反例。</div>`;
    }
  }
  return html;
}

function coverageHtml(cov) {
  let gapTrue = '';
  if (cov.condition_gap_true && !cov.condition_gap_true.empty) {
    const block = {
      set: cov.condition_gap_true,
      singleton_points: [],
      witnesses: cov.condition_gap_witnesses || [],
      component_count: cov.condition_gap_true.intervals.length,
    };
    gapTrue = setRow('条件缺口内的真解', diffHtml(block, 'missing'));
  }
  return `
    <div class="coverage-grid">
      ${setRow('本范围内的题面真解', `<div class="set-value set-expected">${esc(cov.in_range_true.text)}</div>`)}
      ${setRow('子支已录入解集的并集', `<div class="set-value set-claim">${esc(cov.covered_by_children.text)}</div>`)}
      ${setRow('未被子支覆盖的真解（漏解）', diffHtml(cov.uncovered_true, 'missing'))}
      ${setRow('条件未划分到任何子支的区域',
        `<div class="set-value ${cov.condition_gaps.empty ? 'set-empty' : 'set-extra'}">${esc(cov.condition_gaps.text)}</div>`)}
      ${gapTrue}
    </div>`;
}

function nodeHtml(node, index) {
  const badge = `<span class="status-badge status-${node.status}">${STATUS_TEXT[node.status] || node.status}</span>`;
  const scopeText = node.path_scope ? node.path_scope.text : '∅（条件为空）';
  let body = '';
  if (node.warnings && node.warnings.length) {
    body += node.warnings.map((w) => `<div class="warning-line">⚠ ${esc(w)}</div>`).join('');
  }
  if (node.kind === 'leaf') {
    body += leafHtml(node);
  } else {
    body += `
      <div class="coverage-title">父支覆盖检查（范围 = 本支各层条件交集）</div>
      ${coverageHtml(node.coverage)}
      <div class="report-tree" style="margin-top:14px">
        ${node.children.map((c, j) => nodeHtml(c, j + 1)).join('')}
      </div>`;
  }
  return `
    <article class="node-card level${node.level}">
      <div class="node-head">
        <span class="branch-index">第 ${node.level} 层 · 分支 ${index}</span>
        <span class="node-cond">${esc(node.condition_text)}</span>
        ${badge}
        <span class="node-scope">条件交集：${esc(scopeText)}</span>
      </div>
      <div class="node-body">${body}</div>
    </article>`;
}

function leafHtml(n) {
  const correctLine = n.status === 'correct'
    ? `<div class="correct-line">✓ 录入解集与「题面真解 ∩ 各层条件交集」完全一致</div>` : '';
  const denom = (n.denominator_violations || []).length
    ? `<div class="denom-note">⚠ 录入解集中包含 ${n.denominator_violations.length} 个分母为零的点，按题意始终排除：</div>
       <div class="witness-list">${n.denominator_violations.map(witnessCard).join('')}</div>`
    : '';
  return `
    ${correctLine}
    ${setRow('该支标准真解', `<div class="set-value set-expected">${esc(n.expected.text)}</div>`)}
    ${setRow('老师录入解集', `<div class="set-value set-claim ${n.answer.empty ? 'set-empty' : ''}">${esc(n.answer.text)}</div>`)}
    ${setRow('漏解（标准真解 − 录入）', diffHtml(n.missing, 'missing'))}
    ${setRow('增解（录入 − 标准真解）', diffHtml(n.extra, 'extra'))}
    ${denom}`;
}

/* ---------------- 事件绑定 ---------------- */

function bindEvents() {
  $('#gradeBtn').addEventListener('click', () => submitGrade({ scroll: true }));
  $('#exampleBtn').addEventListener('click', async () => {
    state = clone(DEFAULT_STATE);
    saveDraft();
    renderProblem(); renderEditor();
    await submitGrade({ scroll: true });
  });
  $('#correctExampleBtn').addEventListener('click', async () => {
    state = clone(CORRECT_STATE);
    saveDraft();
    renderProblem(); renderEditor();
    await submitGrade({ scroll: true });
  });
  $('#clearBtn').addEventListener('click', () => {
    state = clone(EMPTY_STATE);
    saveDraft();
    renderProblem(); renderEditor();
    clearFieldErrors();
    setStatus('表单已清空（上次报告仍保留在下方）。', '');
  });
  $('#addTopBtn').addEventListener('click', () => {
    state.branches.push({ id: uid(), condition: '', mode: 'leaf', answer: '' });
    saveDraft(); renderEditor();
  });

  document.addEventListener('input', (e) => {
    const el = e.target;
    if (!(el instanceof HTMLInputElement) || !el.dataset.loc) return;
    setByLoc(el.dataset.loc, el.value);
    scheduleSaveDraft();
    if (el.dataset.loc.startsWith('problem.')) updateStatementPreview();
    // 输入时清掉该字段的旧内联错误
    const holder = document.querySelector(`.field-error[data-error-for="${cssAttr(el.dataset.loc)}"]`);
    if (holder) { holder.textContent = ''; holder.classList.remove('show'); }
    el.classList.remove('input-error');
  });

  $$('input[name="op"]').forEach((radio) => {
    radio.addEventListener('change', () => {
      state.problem.op = radio.value;
      scheduleSaveDraft();
      updateStatementPreview();
    });
  });

  $('#branchEditor').addEventListener('click', (e) => {
    const btn = e.target.closest('button[data-action]');
    if (!btn) return;
    const action = btn.dataset.action;
    const top = state.branches.find((b) => b.id === btn.dataset.id);
    if (action === 'set-mode' && top) {
      top.mode = btn.dataset.mode;
      if (top.mode === 'parent' && (!top.children || !top.children.length)) {
        top.children = [{ id: uid(), condition: '', answer: '' }];
      }
      saveDraft(); renderEditor();
    } else if (action === 'remove-top') {
      state.branches = state.branches.filter((b) => b.id !== btn.dataset.id);
      if (!state.branches.length) state.branches.push({ id: uid(), condition: '', mode: 'leaf', answer: '' });
      saveDraft(); renderEditor();
    } else if (action === 'add-child' && top) {
      top.children.push({ id: uid(), condition: '', answer: '' });
      saveDraft(); renderEditor();
    } else if (action === 'remove-child') {
      const t = state.branches.find((b) => b.id === btn.dataset.topId);
      if (t && t.children) {
        t.children = t.children.filter((c) => c.id !== btn.dataset.childId);
        if (!t.children.length) t.children.push({ id: uid(), condition: '', answer: '' });
        saveDraft(); renderEditor();
      }
    }
  });

  document.addEventListener('keydown', (e) => {
    if ((e.ctrlKey || e.metaKey) && e.key === 'Enter') {
      e.preventDefault();
      submitGrade({ scroll: false });
    }
  });
}

/* ---------------- 启动 ---------------- */

function init() {
  bindEvents();
  renderProblem();
  renderEditor();
  if (lastReport && lastReport.ok) renderReport(lastReport, { restored: true });
  // 打开页面即用当前表单批阅一次（默认示例 / 草稿）；
  // 若草稿有录入错误，错误面板出现而恢复的上次报告继续保留。
  submitGrade();
}

document.addEventListener('DOMContentLoaded', init);
