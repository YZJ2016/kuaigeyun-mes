// Source checks for the mobile other-expense category and department selectors.
const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const root = path.resolve(__dirname, '..');
const read = (file) => fs.readFileSync(path.join(root, file), 'utf8');

test('expense category uses the finance expense dictionary with searchable picker', () => {
  const http = read('features/finance/http.uts');
  const page = read('features/finance/expense-create/index.uvue');

  assert.match(http, /EXPENSE_CATEGORIES = '\/api\/v1\/apps\/kuaicaiwu\/finance-misc-categories\/expense'/);
  assert.match(page, /apiGetRows\(withQuery\(EXPENSE_CATEGORIES, query\)\)/);
  assert.match(page, /<sheet-picker title="费用类别"[\s\S]*@search="onCategorySearch"/);
});

test('department candidates come from reference display while membership only supplies the default', () => {
  const http = read('features/finance/http.uts');
  const page = read('features/finance/expense-create/index.uvue');
  const membership = read('shared/api/membership.uts');

  assert.match(http, /DEPARTMENT_REFERENCE = 'system:department'/);
  assert.match(page, /referenceSearch\(DEPARTMENT_REFERENCE, REFERENCE_HOST_OTHER_EXPENSE/);
  assert.match(page, /automaticMembershipDepartment\(list\)/);
  assert.match(page, /if \(editId\.value > 0 \|\| membershipLoaded\) \{ return \}/);
  assert.match(membership, /if \(list\.length == 1\) \{\s*return list\[0\]\s*\}/);
  assert.match(membership, /if \(list\[i\]\.isPrimary\) \{\s*return list\[i\]\s*\}/);
  assert.match(membership, /return null\s*\}/);
  assert.match(page, /<sheet-picker title="部门"[\s\S]*@search="onDepartmentSearch"[\s\S]*@more="loadMoreDepartments"/);
  assert.match(page, /departmentId\.value = Math\.floor\(fieldNumber\(body, 'department_id'\)\)/);
  assert.match(page, /departmentName\.value = fieldText\(body, 'department_name'\)/);
  assert.doesNotMatch(page, /departmentOptions\.length > 1/);
  assert.doesNotMatch(page, /部门：\{\{ departmentName \}\}/);
});

test('saved department echoes in detail and picker text can wrap instead of clipping Chinese', () => {
  const detail = read('features/finance/other-expense-detail/index.uvue');
  const picker = read('shared/ui/sheet-picker.uvue');

  assert.match(detail, /department_name/);
  assert.match(detail, /部门 \{\{ departmentText \}\}/);
  assert.match(picker, /\.picker-field \{[^}]*height: auto/);
  assert.match(picker, /\.picker-value \{[^}]*min-width: 0/);
});
