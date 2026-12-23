"""租户恢复保留树形父子关系（物料分组 / 体系条款）。

纯函数与脚本生成用例不依赖数据库；事务层用例沿用一次性 codex PostgreSQL 容器
（BACKUP_TEST_CONTAINER / BACKUP_TEST_SHARED_DIR），未配置时跳过。
"""
import csv
import os
import subprocess
import tempfile
from pathlib import Path
from types import SimpleNamespace

import pytest

from core.services.system import data_backup_jobs as jobs

GROUPS = "apps_master_data_material_groups"
CLAUSES = "apps_kuaizhizao_qms_iso_clauses"
DEPTS = "core_departments"

GROUP_COLUMNS = ["id", "tenant_id", "code", "parent_id"]
CLAUSE_COLUMNS = ["id", "tenant_id", "clause_code", "parent_id"]
DEPT_COLUMNS = ["id", "tenant_id", "name", "parent_id"]

# 三级树：根 / 两个兄弟 / 孙节点
GROUP_CSV = (
    "id,tenant_id,code,parent_id\n"
    "1,7,G-ROOT,\n"
    "2,7,G-A,1\n"
    "3,7,G-B,1\n"
    "4,7,G-A1,2\n"
)
CLAUSE_CSV = (
    "id,tenant_id,clause_code,parent_id\n"
    "10,7,8,\n"
    "11,7,8.1,10\n"
    "12,7,8.2,10\n"
    "13,7,8.2.1,12\n"
)
DEPT_CSV = "id,tenant_id,name,parent_id\n20,7,D-ROOT,\n21,7,D-A,20\n"

# 部门 parent_id 有正式自引用 FK，使 parent_id 在列名层面“无歧义”指向部门表；
# 受保护树不得因此被推断成指向部门。
DEPT_SELF_FK = {
    "child_table": DEPTS,
    "child_column": "parent_id",
    "parent_table": DEPTS,
    "parent_column": "id",
}


def _plan():
    return {
        GROUPS: (GROUP_COLUMNS, GROUP_CSV),
        CLAUSES: (CLAUSE_COLUMNS, CLAUSE_CSV),
        DEPTS: (DEPT_COLUMNS, DEPT_CSV),
    }


def _pairs(csv_text: str) -> list[tuple[str, str]]:
    rows = list(csv.DictReader(csv_text.splitlines()))
    return [(r["id"], r["parent_id"]) for r in rows]


class FakeConn:
    """模拟目标库：other_tenant_ids 为其它租户已占用的 id，max_ids 为各表 MAX(id)。"""

    def __init__(self, other_tenant_ids: dict[str, set[int]], max_ids: dict[str, int]):
        self.other_tenant_ids = other_tenant_ids
        self.max_ids = max_ids

    async def execute_query_dict(self, sql, args=None):
        if "FROM pg_index" in sql:
            return []
        table = sql.split('FROM "', 1)[1].split('"', 1)[0]
        if "MAX(id)" in sql:
            return [{"max_id": self.max_ids.get(table, 0)}]
        if "AS hit" in sql:
            ids = set(args[0])
            return [{"hit": 1}] if ids & self.other_tenant_ids.get(table, set()) else []
        raise AssertionError(f"unexpected sql: {sql}")


def test_fk_map_pins_protected_tree_parent_to_own_table():
    mapped = jobs._fk_columns_to_serial_parents(
        [DEPT_SELF_FK], {GROUPS, CLAUSES, DEPTS}, _plan()
    )
    assert mapped[GROUPS]["parent_id"] == GROUPS
    assert mapped[CLAUSES]["parent_id"] == CLAUSES
    assert mapped[DEPTS]["parent_id"] == DEPTS


def test_fk_map_skips_protected_tree_not_in_import_plan():
    plan = {DEPTS: (DEPT_COLUMNS, DEPT_CSV)}
    mapped = jobs._fk_columns_to_serial_parents([DEPT_SELF_FK], {DEPTS}, plan)
    assert GROUPS not in mapped and CLAUSES not in mapped


@pytest.mark.asyncio
async def test_remap_with_conflict_keeps_tree_pairs_per_table_offset():
    conn = FakeConn(
        other_tenant_ids={GROUPS: {1}},
        max_ids={GROUPS: 100, CLAUSES: 500, DEPTS: 900},
    )
    remapped = await jobs._remap_import_plan_serial_ids_if_needed(
        _plan(),
        target_tenant_id=7,
        table_pk_map={GROUPS: ["id"], CLAUSES: ["id"], DEPTS: ["id"]},
        table_column_map={t: cols for t, (cols, _csv) in _plan().items()},
        fk_rows=[DEPT_SELF_FK],
        conn=conn,
    )
    assert _pairs(remapped[GROUPS][1]) == [
        ("101", ""),
        ("102", "101"),
        ("103", "101"),
        ("104", "102"),
    ]
    assert _pairs(remapped[CLAUSES][1]) == [
        ("510", ""),
        ("511", "510"),
        ("512", "510"),
        ("513", "512"),
    ]
    assert _pairs(remapped[DEPTS][1]) == [("920", ""), ("921", "920")]


@pytest.mark.asyncio
async def test_remap_without_conflict_keeps_original_tree():
    conn = FakeConn(other_tenant_ids={}, max_ids={GROUPS: 100, CLAUSES: 500})
    plan = _plan()
    remapped = await jobs._remap_import_plan_serial_ids_if_needed(
        plan,
        target_tenant_id=7,
        table_pk_map={GROUPS: ["id"], CLAUSES: ["id"], DEPTS: ["id"]},
        table_column_map={t: cols for t, (cols, _csv) in plan.items()},
        fk_rows=[DEPT_SELF_FK],
        conn=conn,
    )
    assert remapped[GROUPS][1] == GROUP_CSV
    assert remapped[CLAUSES][1] == CLAUSE_CSV


def _capture_script(monkeypatch, import_plan, fk_rows=(), fk_constraints=()):
    scripts = []

    def capture(cmd, **kwargs):
        scripts.append(Path(cmd[-1]).read_text())
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(jobs.subprocess, "run", capture)
    monkeypatch.setattr(jobs, "_psql_base_cmd", lambda: ["psql-fixture"])
    monkeypatch.setattr(jobs, "_psql_env", lambda: {})
    tables = list(import_plan.keys())
    jobs._run_tenant_restore_transaction(
        delete_order=tables,
        insert_order=tables,
        import_plan=import_plan,
        target_tenant_id=7,
        source_tenant_id=7,
        table_pk_map={t: ["id"] for t in tables},
        table_column_meta={},
        table_column_map={t: cols for t, (cols, _csv) in import_plan.items()},
        fk_rows=list(fk_rows),
        fk_constraints=list(fk_constraints),
    )
    return scripts[0]


def test_integrity_check_runs_before_cleanup_and_before_commit(monkeypatch):
    group_self_fk = {
        "child_table": GROUPS,
        "child_column": "parent_id",
        "parent_table": GROUPS,
        "parent_column": "id",
    }
    sql = _capture_script(
        monkeypatch,
        {GROUPS: (GROUP_COLUMNS, GROUP_CSV), CLAUSES: (CLAUSE_COLUMNS, CLAUSE_CSV)},
        fk_rows=[group_self_fk],
        fk_constraints=[
            {
                "constraint_name": "fk_groups_parent",
                "child_table": GROUPS,
                "constraint_def": f"FOREIGN KEY (parent_id) REFERENCES {GROUPS}(id)",
            }
        ],
    )
    lines = sql.splitlines()
    check_lines = [i for i, line in enumerate(lines) if "树形上级无法解析" in line]
    group_checks = [i for i in check_lines if f"'{GROUPS}'" in lines[i]]
    clause_checks = [i for i in check_lines if f"'{CLAUSES}'" in lines[i]]
    assert len(group_checks) == 2 and len(clause_checks) == 2
    last_copy = max(i for i, line in enumerate(lines) if line.startswith("\\copy"))
    nullify = next(i for i, line in enumerate(lines) if 'SET "parent_id" = NULL' in line)
    add_fk = next(i for i, line in enumerate(lines) if 'ADD CONSTRAINT "fk_groups_parent"' in line)
    commit = lines.index("COMMIT;")
    # 第一次：COPY 之后、置空之前；第二次：置空之后、重建约束与提交之前
    assert last_copy < min(group_checks) < nullify
    assert nullify < max(group_checks) < add_fk < commit
    assert "p.tenant_id = c.tenant_id" in lines[group_checks[0]]
    assert "c.tenant_id IN (7)" in lines[clause_checks[0]]


def test_integrity_check_skipped_for_unprotected_tables(monkeypatch):
    sql = _capture_script(monkeypatch, {DEPTS: (DEPT_COLUMNS, DEPT_CSV)})
    assert "树形上级无法解析" not in sql


@pytest.fixture
def postgres(monkeypatch):
    container = os.environ.get("BACKUP_TEST_CONTAINER")
    directory = os.environ.get("BACKUP_TEST_SHARED_DIR")
    if not container or not directory:
        pytest.skip("需要一次性 PostgreSQL 容器与共享临时目录")
    if not container.startswith("codex-") or not Path(directory).resolve().is_relative_to("/private/tmp"):
        pytest.fail("拒绝在非 codex 测试环境执行恢复测试")
    cmd = ["docker", "exec", "-i", container, "psql", "-U", "postgres", "-d", "codex_stock_test", "-v", "ON_ERROR_STOP=1"]

    def query(sql):
        return subprocess.run([*cmd, "-At"], input=sql, text=True, capture_output=True, check=True).stdout.strip()

    query(f'''
        DROP TABLE IF EXISTS "{CLAUSES}";
        CREATE TABLE IF NOT EXISTS core_users (id integer PRIMARY KEY, tenant_id integer);
        CREATE TABLE IF NOT EXISTS core_roles (id integer PRIMARY KEY, tenant_id integer);
        CREATE TABLE IF NOT EXISTS core_access_policies (id integer PRIMARY KEY, tenant_id integer);
        CREATE TABLE IF NOT EXISTS core_user_roles (user_id integer, role_id integer);
        CREATE TABLE IF NOT EXISTS core_role_permissions (role_id integer);
        CREATE TABLE IF NOT EXISTS core_policy_bindings (policy_id integer, subject_type text, subject_id integer);
        CREATE TABLE "{CLAUSES}" (id integer PRIMARY KEY, tenant_id integer, clause_code text, parent_id integer);
        INSERT INTO "{CLAUSES}" VALUES (1,7,'old',NULL), (50,8,'other',NULL);
    ''')
    monkeypatch.setattr(jobs, "_psql_base_cmd", lambda: cmd)
    monkeypatch.setattr(jobs, "_psql_env", lambda: os.environ.copy())
    monkeypatch.setattr(tempfile, "tempdir", directory)
    yield query
    query(f'DROP TABLE IF EXISTS "{CLAUSES}"')


def _restore_clauses(csv_text):
    jobs._run_tenant_restore_transaction(
        delete_order=[CLAUSES],
        insert_order=[CLAUSES],
        import_plan={CLAUSES: (CLAUSE_COLUMNS, csv_text)},
        target_tenant_id=7,
        source_tenant_id=7,
        table_pk_map={CLAUSES: ["id"]},
        table_column_meta={},
        table_column_map={CLAUSES: CLAUSE_COLUMNS},
        fk_rows=[],
        fk_constraints=[],
    )


SNAPSHOT_SQL = f'SELECT id || \':\' || tenant_id || \':\' || clause_code FROM "{CLAUSES}" ORDER BY id'


@pytest.mark.parametrize(
    "broken_csv",
    [
        # 缺父：99 不存在
        "id,tenant_id,clause_code,parent_id\n10,7,8,\n11,7,8.1,99\n",
        # 跨租户父编号：50 属于租户 8
        "id,tenant_id,clause_code,parent_id\n10,7,8,\n11,7,8.1,50\n",
    ],
)
def test_broken_tree_rolls_back_both_tenants_unchanged(postgres, broken_csv):
    before = postgres(SNAPSHOT_SQL)
    with pytest.raises(RuntimeError, match="已回滚"):
        _restore_clauses(broken_csv)
    assert postgres(SNAPSHOT_SQL) == before


def test_intact_tree_restores(postgres):
    _restore_clauses(CLAUSE_CSV)
    assert postgres(
        f'SELECT id || \':\' || COALESCE(parent_id::text, \'\') FROM "{CLAUSES}" WHERE tenant_id = 7 ORDER BY id'
    ) == "10:\n11:10\n12:10\n13:12"
    assert postgres(f'SELECT clause_code FROM "{CLAUSES}" WHERE tenant_id = 8') == "other"
