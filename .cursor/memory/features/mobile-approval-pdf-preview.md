---
title: uni-app x 移动审批附件 PDF 预览
slug: mobile-approval-pdf-preview
status: delivered
domain: mobile
when: 改 /mobile/approval/detail 深链、移动审批附件、pdf.js 静态预览或审批通知打开链接
keywords:
  - /mobile/approval/detail
  - approval-pdf-view
  - static/pdfjs
  - getFilePreview
  - openRegisteredDeepLinkEntry
standard: 移动 H5 审批附件用 features/approval 详情页加 static/pdfjs 本地 canvas 预览，不接入外部预览服务
---

# uni-app x 移动审批附件 PDF 预览

## 目标

企业微信或站内消息从 `/mobile/approval/detail` 打开审批详情后，PDF 附件在移动 H5 内用本地 pdf.js 预览，中文按 bundled cmap 与标准字体资源绘制。

## 何时读 / 禁止另起

- 何时读：审批通知深链、`/mobile/` 冷启动、审批附件打开方式、PDF 中文缺字/重影/缩放模糊。
- 禁止：不要把附件送往外部预览服务；不要把带 preview token 的下载 URL 写进 uni-app 页面路由或日志；不要为 PDF 再引入第二套移动预览组件。

## 标准入口

| 层 | 标准 |
|----|------|
| 移动包 | `kuaigeyun-client/riveredge-app-mobile/features/approval/index.uts` 注册 `/approval/detail` 与 `/approval/pdf-view`，仅 H5 |
| 深链 | `kuaigeyun-client/riveredge-app-mobile/App.uvue` 的 `openRegisteredDeepLinkEntry` 先存 pending entry，再进入既有登录流程 |
| 详情 | `kuaigeyun-client/riveredge-app-mobile/features/approval/detail/index.uvue` 通过 `/core/approval-instances/h5-detail/{uuid}` 取详情 |
| 附件授权 | `kuaigeyun-client/riveredge-app-mobile/features/approval/http.uts` 调 `/core/files/{uuid}/preview`；预览页再解析 `preview_url` |
| PDF 渲染 | `kuaigeyun-client/riveredge-app-mobile/static/pdfjs/viewer.html` + `viewer.js` + `pdf.min.mjs`，canvas 按 devicePixelRatio 绘制 |
| BE 深链 | `riveredge-backend/src/core/services/approval/approval_instance_service.py` 与 `approval_wecom_push_service.py` 生成 `/mobile/approval/detail?uuid=...` |

## 关键文件

| 角色 | 路径 |
|------|------|
| 移动详情页 | `kuaigeyun-client/riveredge-app-mobile/features/approval/detail/index.uvue` |
| PDF 宿主页 | `kuaigeyun-client/riveredge-app-mobile/features/approval/pdf-view/index.uvue` |
| PDF viewer | `kuaigeyun-client/riveredge-app-mobile/static/pdfjs/viewer.js` |
| vendor 清单 | `kuaigeyun-client/riveredge-app-mobile/static/pdfjs/VENDOR.md` |
| 页面注册 | `kuaigeyun-client/riveredge-app-mobile/pages.json` |
| 包注册 | `kuaigeyun-client/riveredge-app-mobile/shell/registry/index.uts` |
| 工作台过滤 | `kuaigeyun-client/riveredge-app-mobile/shell/workbench/load.uts` |
| 站内信链接 | `riveredge-backend/src/core/services/approval/approval_instance_service.py` |
| 企微链接 | `riveredge-backend/src/core/services/messaging/approval_wecom_push_service.py` |

## 扩展点

1. 新移动公开页先在功能包注册 route/page_path/platforms/in_workbench，再把真实页面加入 `pages.json`。
2. 需要冷启动深链时复用 `setPendingEntry` + 登录后工作台恢复链路，不要让公开美化路径直接冒充 `pages.json` 页面。
3. 新附件类型仍从 `getFilePreview` 开始；只有 PDF 在 H5 进入内嵌 viewer，图片走 `uni.previewImage`，其他类型外开。

## 踩坑

- `/mobile/approval/detail?...` 是公开美化路径，不是 `pages.json` 真实页面；冷启动必须由 App launch 转交登录流程。
- `pdf-view` 路由只携带附件 uuid 和显示名，不携带 credentialed download URL。
- viewer 只用 canvas，不启用 text layer；否则中文样本会出现第二遍叠字。
- pdf.js 需要完整 `cmaps/` 与 `standard_fonts/`；只带核心 JS 会导致中文缺字或字体回退。
- 审批详情本单元只读展示，不代表已实现移动审批同意/驳回动作。

## 关联

- `features/mobile-approval-uni-audit-parity.md`
- `features/approval-completion-notification-outbox.md`
- `principles/three-repo-map.md`
