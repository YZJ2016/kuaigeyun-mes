---
title: 备份分块传输与进度局部刷新
slug: backup-transfer-progress
status: delivered
domain: system
when: 改数据备份上传、下载、恢复、进度轮询或全局网络错误提示时
keywords:
  - data backup
  - transfer_id
  - transfer-status
  - beginFileTransferProtection
  - 备份进度
standard: 上传按块写盘；下载用 transfer_id 跟踪服务端终态；执行中按 uuid 轮询详情并局部合并
---

# 备份分块传输与进度局部刷新

## 目标

大备份上传/下载不把 API 进程或列表页拖死；传输期间全局「服务连接中断」不覆盖正在进行传输的页面。

## 何时读 / 禁止另起

- 何时读：改备份上传/下载接口、备份列表进度、全局网络错误弹窗或文件长传输超时。
- 禁止：不要整包 `await file.read()`；不要恢复定时整表 `reload()` 刷进度；不要用固定秒数猜浏览器下载已结束。

## 标准入口

| 层 | 标准 |
|----|------|
| BE 上传 | `DataBackupService.upload_backup_file` 按 1MiB 块写 zip，失败清理半成品 |
| BE 下载 | `BackupDownloadService` 签发含 `transfer_id` 的 token；`TrackedBackupDownloadResponse` 写终态 |
| BE 状态 | `GET /core/data-backups/transfer-status/{transfer_id}` 用同一张 download token 查询 |
| FE 传输保护 | `utils/fileTransferErrorGuard.ts` 计数，`errorRecovery.ts` 在传输期间抑制全局断连弹窗 |
| FE 进度 | `pages/system/data-backups/index.tsx` 用 `onTableDataChange` 发现活动任务，按 uuid 详情轮询合并 |

## 关键文件

| 角色 | 路径 |
|------|------|
| BE | `riveredge-backend/src/core/api/data_backups/data_backups.py` |
| BE | `riveredge-backend/src/core/services/system/backup_download_service.py` |
| BE | `riveredge-backend/src/core/services/system/data_backup_service.py` |
| FE | `riveredge-frontend/src/services/dataBackup.ts` |
| FE | `riveredge-frontend/src/pages/system/data-backups/index.tsx` |
| FE | `riveredge-frontend/src/utils/fileTransferErrorGuard.ts` |

## 扩展点

1. 新的大文件传输可复用 `beginFileTransferProtection`，但如果走浏览器原生下载，必须有服务端终态或等价完成信号才能释放。
2. 进度合并以终态优先、其次 `updated_at` 较新者为准，避免旧整页响应盖回新进度。

## 踩坑

- 浏览器 `<a download>` 不受 fetch `AbortController`/超时控制；固定时间释放保护会误恢复全局弹窗。
- `transfer_id` 必须同时在 URL query 与 JWT payload 内，后端校验一致，不能只信客户端传入值。
- 备份列表行可能来自较早响应； terminal 状态永远优先于 running/pending。

## 关联

- `README.md`（路由行已加）
