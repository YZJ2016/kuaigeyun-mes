/**
 * 大文件传输期间的全局错误处理保护计数。
 *
 * 上传/下载可能长时间占用服务端连接。并发业务请求此时失败仍按本请求错误向上传递，
 * 不能把「服务连接中断」全局弹窗和整页刷新叠加到用户正在进行的传输上。
 * 只有最后一个传输释放后，全局网络/网关错误处理才恢复。
 */
let activeFileTransfers = 0;

export function isFileTransferActive(): boolean {
  return activeFileTransfers > 0;
}

export function beginFileTransferProtection(): () => void {
  activeFileTransfers += 1;
  let released = false;
  return () => {
    if (released) return;
    released = true;
    activeFileTransfers = Math.max(0, activeFileTransfers - 1);
  };
}
