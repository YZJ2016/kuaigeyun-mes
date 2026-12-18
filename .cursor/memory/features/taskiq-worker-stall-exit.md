---
title: Taskiq worker 停滞退出
slug: taskiq-worker-stall-exit
status: delivered
domain: scheduler
when: 改后台任务进程领任务失活或事件循环心跳退出时
keywords:
  - worker_liveness
  - install_worker_liveness
  - LOOP_STALL_SECONDS
standard: worker 内心跳与领任务检测，超时 os._exit；由 systemd Restart=always 拉起
---

# Taskiq worker 停滞退出

## 目标

事件循环超过 3 分钟没有心跳，或不再领取任务，进程退出。不另写看门狗进程。

## 何时读 / 禁止另起

- 何时读：Taskiq worker 卡住、定时同步要等人工重启
- 禁止：用设备或视觉心跳代替；按业务队列表旧记录判断；在应用里再套一层循环重启

## 标准入口

| 层 | 标准 |
|----|------|
| BE | `riveredge-backend/src/core/tasks/worker_liveness.py` |
| 挂载 | `taskiq_app._on_worker_startup` → `install_worker_liveness` |
| 拉起 | `fast-deploy/templates/riveredge-taskiq-worker.service.template` 的 `Restart=always` |

## 踩坑

- 心跳必须由事件循环刷新。长异步任务仍能调度心跳，不算心跳丢失。
- 空闲等待通知且监听连接仍开着，不算领任务失活。领取查询卡住、监听连接断开，或一直没有进入领取，才退出。
- 退出日志只有失活原因，不写连接串。
