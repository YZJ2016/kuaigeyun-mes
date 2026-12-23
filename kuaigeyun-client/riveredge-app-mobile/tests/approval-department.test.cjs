// 手机送审选择审批部门（spec 551）。只转换并执行真实脚本，模拟平台 API；不代表 UTS 原生编译通过。
const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const ts = require('../../../riveredge-frontend/node_modules/typescript');
const root = path.resolve(__dirname, '..');

class FakeJson {
  set(k, v) { this[k] = v; }
  getString(k) { return typeof this[k] === 'string' ? this[k] : null; }
  getNumber(k) { return typeof this[k] === 'number' ? this[k] : null; }
  getBoolean(k) { return typeof this[k] === 'boolean' ? this[k] : null; }
  getJSON(k) { return this[k] ?? null; }
  getArray(k) { return Array.isArray(this[k]) ? this[k] : null; }
}

function scriptOf(file) {
  const source = fs.readFileSync(path.join(root, file), 'utf8');
  return file.endsWith('.uts') ? source : source.match(/<script setup lang="uts">([\s\S]*?)<\/script>/)[1];
}

function run(file, extra = {}) {
  const globals = {
    exports: {}, console, ref: v => ({ value: v }), computed: fn => ({ get value() { return fn(); } }),
    UTSJSONObject: FakeJson, onLoad() {}, onShow() {}, watch() {}, defineProps: () => ({}), defineEmits: () => () => {},
    fieldText: (row, k) => row?.[k] == null ? '' : String(row[k]),
    fieldNumber: (row, k) => Number(row?.[k] ?? 0),
    fieldBool: (row, k, d) => typeof row?.[k] === 'boolean' ? row[k] : d,
    fieldId: row => Number(row?.id ?? 0),
    asJsonObject: raw => raw ?? null,
    errorText: e => e.message,
    ...extra,
  };
  const ctx = vm.createContext(globals);
  const output = ts.transpileModule(scriptOf(file).replace(/import[\s\S]*?from ['"][^'"]+['"]/g, ''),
    { compilerOptions: { target: ts.ScriptTarget.ES2020, module: ts.ModuleKind.CommonJS }, reportDiagnostics: true });
  assert.equal((output.diagnostics ?? []).filter(d => d.category === ts.DiagnosticCategory.Error).length, 0, file);
  vm.runInContext(output.outputText, ctx);
  return expr => vm.runInContext(expr, ctx);
}

const hints = (required, uuids, defaultUuid) => ({
  required, defaultUuid,
  options: uuids.map((uuid, i) => ({ uuid, name: '部门' + uuid, isPrimary: i === 0 })),
});
const needsChoice = h => h.required && h.options.length > 1;

test('changed files keep valid syntax, imports and template tags', () => {
  const files = [
    'shared/api/membership.uts', 'shared/ui/approval-department-sheet.uvue',
    'features/purchase/audit.uts', 'features/finance/audit.uts',
    'features/purchase/requisition-create/index.uvue', 'features/purchase/requisition-detail/index.uvue',
    'features/finance/expense-create/index.uvue', 'features/finance/other-expense-detail/index.uvue',
    'features/purchase/arrival-delays/index.uvue', 'features/purchase/arrival-delay-create/index.uvue',
    'features/purchase/arrival-delay-detail/index.uvue',
    'features/finance/expense-applications/index.uvue', 'features/finance/expense-application-create/index.uvue',
    'features/finance/expense-application-detail/index.uvue',
  ];
  for (const file of files) {
    const source = fs.readFileSync(path.join(root, file), 'utf8');
    const script = scriptOf(file);
    const output = ts.transpileModule(script, { compilerOptions: { target: ts.ScriptTarget.ES2020, module: ts.ModuleKind.CommonJS }, reportDiagnostics: true });
    assert.deepEqual((output.diagnostics ?? []).filter(d => d.category === ts.DiagnosticCategory.Error).map(d => d.messageText), [], file);
    for (const match of script.matchAll(/from\s+['"](\.[^'"]+)['"]/g)) {
      assert.ok(fs.existsSync(path.resolve(root, path.dirname(file), match[1])), file + ': ' + match[1]);
    }
    if (!file.endsWith('.uvue')) continue;
    const template = source.match(/<template>([\s\S]*?)<\/template>/)[1];
    const stack = [];
    for (const match of template.matchAll(/<(\/?)([\w-]+)((?:"[^"]*"|'[^']*'|[^'">])*)>/g)) {
      const [, closing, tag, attrs] = match;
      if (closing) assert.equal(stack.pop(), tag, file + ': ' + tag);
      else if (!attrs.trim().endsWith('/')) stack.push(tag);
    }
    assert.equal(stack.length, 0, file + ': unclosed tags');
  }
});

test('hints come from the per-document submit-initiator-nodes, not /auth/me', async () => {
  const calls = [];
  const exec = run('shared/api/membership.uts', {
    request: async o => {
      calls.push(o);
      return {
        hierarchy_department_required: true,
        default_hierarchy_department_uuid: 'd-main',
        hierarchy_department_options: [
          { uuid: 'd-main', name: '生产部', is_primary: true },
          { uuid: 'd-part', name: '采购部', is_primary: false },
        ],
      };
    },
  });
  const h = await exec("exports.fetchApprovalDepartmentHints('purchase_request', 12)");
  assert.equal(calls[0].method, 'GET');
  assert.equal(calls[0].path, '/api/v1/core/uni-audit/purchase_request/submit-initiator-nodes');
  assert.equal(calls[0].query.entity_id, 12);
  assert.equal(h.required, true);
  assert.equal(h.defaultUuid, 'd-main');
  assert.equal(JSON.stringify(h.options.map(o => [o.uuid, o.isPrimary])), JSON.stringify([['d-main', true], ['d-part', false]]));
  assert.equal(exec('exports.approvalDepartmentNeedsChoice')(h), true);
  assert.equal(exec('exports.approvalDepartmentNeedsChoice')(hints(true, ['a'], 'a')), false);
  assert.equal(exec('exports.approvalDepartmentNeedsChoice')(hints(false, ['a', 'b'], 'a')), false);
});

for (const [file, entity, fnName, submittedCaps] of [
  ['features/purchase/audit.uts', 'purchase_request', 'advanceRequisitionSubmit', { audit: Object.assign(new FakeJson(), { allowed_actions: ['submit_review'] }) }],
  ['features/finance/audit.uts', 'other_expense', 'advanceExpenseSubmit', { capabilities: Object.assign(new FakeJson(), { submit_review: Object.assign(new FakeJson(), { allowed: true }) }) }],
  ['features/finance/audit.uts', 'other_expense_application', 'advanceExpenseApplicationSubmit', { capabilities: Object.assign(new FakeJson(), { submit_review: Object.assign(new FakeJson(), { allowed: true }) }) }],
]) {
  test(`${entity}: department only rides on submit_review; submitted docs skip submit`, async () => {
    const calls = [];
    const exec = run(file, {
      request: async o => { calls.push(o); return {}; },
      EXPENSE_AUDIT_ENTITY: 'other_expense', OTHER_EXPENSES: '/x', apiGet: async () => ({}),
      EXPENSE_APPLICATION_AUDIT_ENTITY: 'other_expense_application', OTHER_EXPENSE_APPLICATIONS: '/x',
      ARRIVAL_DELAY_AUDIT_ENTITY: 'purchase_arrival_delay',
    });
    const draft = Object.assign(new FakeJson(), { id: 5, capabilities: Object.assign(new FakeJson(), { submit: Object.assign(new FakeJson(), { allowed: true }) }) });
    await exec(`exports.${fnName}`)(draft, 'd-part');
    assert.deepEqual(calls.map(c => c.path.split('/').pop()), ['submit', 'submit_review']);
    assert.equal(calls[0].body, null);
    assert.equal(calls[1].body.hierarchy_department_uuid, 'd-part');
    assert.ok(calls[1].path.includes('/uni-audit/' + entity + '/5/'));

    calls.length = 0;
    const submitted = Object.assign(new FakeJson(), { id: 5 }, submittedCaps);
    await exec(`exports.${fnName}`)(submitted, '');
    assert.deepEqual(calls.map(c => c.path.split('/').pop()), ['submit_review']);
    assert.equal(calls[0].body, null);
  });
}

test('purchase_arrival_delay: department rides on the one-shot submit body', async () => {
  const calls = [];
  const exec = run('features/purchase/audit.uts', {
    request: async o => { calls.push(o); return {}; },
    ARRIVAL_DELAY_AUDIT_ENTITY: 'purchase_arrival_delay',
  });
  const draft = Object.assign(new FakeJson(), { id: 9, status: 'DRAFT' });
  await exec('exports.advanceArrivalDelaySubmit')(draft, 'd-part');
  assert.deepEqual(calls.map(c => c.path.split('/').pop()), ['submit']);
  assert.equal(calls[0].body.hierarchy_department_uuid, 'd-part');
  assert.ok(calls[0].path.includes('/uni-audit/purchase_arrival_delay/9/'));

  calls.length = 0;
  await exec('exports.advanceArrivalDelaySubmit')(draft, '');
  assert.deepEqual(calls.map(c => c.path.split('/').pop()), ['submit']);
  assert.equal(calls[0].body, null);
});

for (const [file, fetchName, advanceName] of [
  ['features/purchase/requisition-detail/index.uvue', 'fetchRequisitionApprovalDepartments', 'advanceRequisitionSubmit'],
  ['features/finance/other-expense-detail/index.uvue', 'fetchExpenseApprovalDepartments', 'advanceExpenseSubmit'],
  ['features/purchase/arrival-delay-detail/index.uvue', 'fetchArrivalDelayApprovalDepartments', 'advanceArrivalDelaySubmit'],
  ['features/finance/expense-application-detail/index.uvue', 'fetchExpenseApplicationApprovalDepartments', 'advanceExpenseApplicationSubmit'],
]) {
  test(`${file}: multi-membership asks first, cancel submits nothing, confirm passes the choice`, async () => {
    let current = hints(true, ['d-main', 'd-part'], 'd-main');
    const advances = [];
    const exec = run(file, {
      request: async () => ({ id: 3 }),
      uni: { showToast() {}, navigateTo() {} },
      approvalDepartmentNeedsChoice: needsChoice,
      [fetchName]: async () => current,
      [advanceName]: async (row, uuid) => { advances.push(uuid); return {}; },
    });
    exec("docId.value = 3; doc.value = { id: 3 }");
    await exec('submitReview()');
    assert.equal(exec('deptSheetVisible.value'), true);
    assert.equal(exec('deptSelectedUuid.value'), 'd-main');
    assert.equal(advances.length, 0);
    exec('cancelApprovalDepartment()');
    assert.equal(exec('deptSheetVisible.value'), false);
    assert.equal(advances.length, 0);

    await exec('submitReview()');
    exec("chooseApprovalDepartment('d-part')");
    await exec("runSubmit(deptSelectedUuid.value)");
    assert.deepEqual(advances, ['d-part']);
    assert.equal(exec('deptSheetVisible.value'), false);

    current = hints(true, ['d-only'], 'd-only');
    exec('doc.value = { id: 3 }');
    await exec('submitReview()');
    assert.equal(exec('deptSheetVisible.value'), false);
    assert.deepEqual(advances, ['d-part', '']);
  });
}

for (const [file, saveName, fetchName, advanceName, detail] of [
  ['features/purchase/requisition-create/index.uvue', 'saveRequisition', 'fetchRequisitionApprovalDepartments', 'advanceRequisitionSubmit', '/features/purchase/requisition-detail/index?id=8'],
  ['features/finance/expense-create/index.uvue', 'saveExpense', 'fetchExpenseApprovalDepartments', 'advanceExpenseSubmit', '/features/finance/other-expense-detail/index?id=8'],
  ['features/finance/expense-application-create/index.uvue', 'saveApplication', 'fetchExpenseApplicationApprovalDepartments', 'advanceExpenseApplicationSubmit', '/features/finance/expense-application-detail/index?id=8'],
  ['features/purchase/arrival-delay-create/index.uvue', 'saveReport', 'fetchArrivalDelayApprovalDepartments', 'advanceArrivalDelaySubmit', '/features/purchase/arrival-delay-detail/index?id=8'],
]) {
  test(`${file}: cancel keeps the saved draft and opens its detail without submitting`, async () => {
    const advances = [];
    const redirects = [];
    const exec = run(file, {
      uni: { showToast() {}, redirectTo: o => redirects.push(o.url), navigateBack() {}, setNavigationBarTitle() {} },
      approvalDepartmentNeedsChoice: needsChoice,
      [fetchName]: async () => hints(true, ['d-main', 'd-part'], 'd-main'),
      [advanceName]: async (row, uuid) => { advances.push(uuid); return {}; },
    });
    exec(`${saveName} = async () => ({ id: 8 })`);
    await exec('saveAndSubmit()');
    assert.equal(exec('deptSheetVisible.value'), true);
    assert.equal(advances.length, 0);
    exec('cancelApprovalDepartment()');
    assert.equal(advances.length, 0);
    assert.deepEqual(redirects, [detail]);

    redirects.length = 0;
    await exec('saveAndSubmit()');
    exec("confirmApprovalDepartment('d-part')");
    await new Promise(r => setImmediate(r));
    assert.deepEqual(advances, ['d-part']);
    assert.deepEqual(redirects, [detail]);
  });
}
