import { http } from '@kit.NetworkKit';
import { fileIo } from '@kit.CoreFileKit';

export const MAX_HUB_FILE_BYTES: number = 100 * 1024 * 1024; // 100 MB consistent with Windows server
const STREAM_CHUNK_BYTES: number = 1024 * 1024; // 1 MB chunked copy

export interface RelayConfig {
  host: string;
  port: number;
  token: string;
  enabled: boolean;
}

export interface HubRecord {
  id: string;
  kind: string;
  title: string;
  text: string;
  file_name: string;
  direction: string;
  created_at: number;
  download_ticket?: string;
}

export interface OtpHistoryItem {
  id: string;
  code: string;
  sender: string;
  raw_text: string;
  source: string;
  created_at: number;
}

export interface HubSyncData {
  items: HubRecord[];
  otps: OtpHistoryItem[];
}

export type RelayStatus = 'accepted' | 'paused' | 'ignored' | 'error';

export interface RelayResult {
  ok: boolean;
  status: RelayStatus;
  message: string;
}

interface ServerActionBody {
  ok?: boolean;
  status?: string;
  paused?: boolean;
  ignored?: boolean;
  reason?: string;
  detail?: string;
}

export class RelayClient {
  private baseUrl(cfg: RelayConfig): string {
    return `http://${cfg.host.trim()}:${cfg.port}`;
  }

  private parseActionResponse(resp: http.HttpResponse, successMsg: string): RelayResult {
    let body: ServerActionBody = {};
    if (typeof resp.result === 'string' && resp.result.trim().length > 0) {
      try {
        body = JSON.parse(resp.result) as ServerActionBody;
      } catch (_e) {
      }
    }

    const isPaused =
      resp.responseCode === 503 && (body.paused === true || body.reason === 'relay_paused') ||
      body.paused === true ||
      body.reason === 'relay_paused';

    if (isPaused) {
      return {
        ok: false,
        status: 'paused',
        message: body.detail || '电脑端已暂停接收，内容未清空'
      };
    }

    if (resp.responseCode === 401) {
      return {
        ok: false,
        status: 'error',
        message: '安全口令 (Token) 不正确，请扫码重新配对'
      };
    }

    if (resp.responseCode === 413) {
      return {
        ok: false,
        status: 'error',
        message: body.detail || '文件超过 100 MB 大小上限'
      };
    }

    if (resp.responseCode === 503) {
      return {
        ok: false,
        status: 'error',
        message: body.detail || '电脑端服务暂不可用，请检查口令配置'
      };
    }

    if (resp.responseCode === 200) {
      if (body.ignored === true || body.status === 'ignored') {
        return {
          ok: false,
          status: 'ignored',
          message: body.detail || '内容未识别为验证码，已留在手机端'
        };
      }
      if (body.ok === false) {
        return {
          ok: false,
          status: 'error',
          message: body.detail || '电脑端未接收该请求'
        };
      }
      return {
        ok: true,
        status: 'accepted',
        message: successMsg
      };
    }

    return {
      ok: false,
      status: 'error',
      message: body.detail || `发送失败 (HTTP ${resp.responseCode})`
    };
  }

  async ping(cfg: RelayConfig): Promise<RelayResult> {
    const req = http.createHttp();
    try {
      const resp = await req.request(`${this.baseUrl(cfg)}/api/ping`, {
        method: http.RequestMethod.GET,
        connectTimeout: 5000,
        readTimeout: 5000
      });
      if (resp.responseCode === 200) {
        return { ok: true, status: 'accepted', message: '已连接家庭局域网 Windows 端' };
      }
      return { ok: false, status: 'error', message: `连接异常 (HTTP ${resp.responseCode})` };
    } catch (_e) {
      return { ok: false, status: 'error', message: '无法连接电脑，请检查同一 Wi-Fi 与防火墙' };
    } finally {
      req.destroy();
    }
  }

  async sendOtp(cfg: RelayConfig, text: string, code: string = '', sender: string = ''): Promise<RelayResult> {
    if (!cfg.enabled) {
      return { ok: false, status: 'paused', message: '手机端转发总开关已关闭' };
    }
    const req = http.createHttp();
    try {
      const resp = await req.request(`${this.baseUrl(cfg)}/api/otp`, {
        method: http.RequestMethod.POST,
        header: {
          'Content-Type': 'application/json',
          'X-Relay-Token': cfg.token.trim()
        },
        extraData: JSON.stringify({
          text,
          code,
          sender,
          allow_bare_code: true
        }),
        connectTimeout: 6000,
        readTimeout: 6000
      });
      return this.parseActionResponse(resp, `验证码已弹出到电脑底部：${code || '已识别'}`);
    } catch (_e) {
      return { ok: false, status: 'error', message: '网络请求失败，请确认 Windows 端正在运行' };
    } finally {
      req.destroy();
    }
  }

  async sendHubText(cfg: RelayConfig, text: string, title: string = ''): Promise<RelayResult> {
    if (!cfg.enabled) {
      return { ok: false, status: 'paused', message: '手机端转发总开关已关闭' };
    }
    const req = http.createHttp();
    try {
      const resp = await req.request(`${this.baseUrl(cfg)}/api/hub/text`, {
        method: http.RequestMethod.POST,
        header: {
          'Content-Type': 'application/json',
          'X-Relay-Token': cfg.token.trim()
        },
        extraData: JSON.stringify({ text, title }),
        connectTimeout: 6000,
        readTimeout: 6000
      });
      return this.parseActionResponse(resp, '中转站文本已同步到 Windows');
    } catch (_e) {
      return { ok: false, status: 'error', message: '同步异常，请检查局域网连接' };
    } finally {
      req.destroy();
    }
  }

  async sendFileUri(cfg: RelayConfig, uri: string, cacheDir: string = ''): Promise<RelayResult> {
    if (!cfg.enabled) {
      return { ok: false, status: 'paused', message: '手机端转发总开关已关闭' };
    }
    const req = http.createHttp();
    let srcFile: fileIo.File | null = null;
    let tmpFile: fileIo.File | null = null;
    let tmpPath: string = '';
    try {
      srcFile = fileIo.openSync(uri, fileIo.OpenMode.READ_ONLY);
      const stat = fileIo.statSync(srcFile.fd);
      if (stat.size <= 0) {
        return { ok: false, status: 'error', message: '空文件无法发送' };
      }
      if (stat.size > MAX_HUB_FILE_BYTES) {
        const limitMb = Math.floor(MAX_HUB_FILE_BYTES / (1024 * 1024));
        return { ok: false, status: 'error', message: `文件超过 ${limitMb} MB 上限，无法发送` };
      }

      const parts = uri.split('/');
      const rawName = parts.length > 0 ? decodeURIComponent(parts[parts.length - 1]) : 'harmony_file.bin';
      const fileName = rawName.length > 0 ? rawName : 'harmony_file.bin';

      let formItem: http.MultiFormData;
      if (cacheDir.length > 0) {
        // Stream-copy URI to sandbox temp file in 1 MB chunks so large files never spike JS heap
        tmpPath = `${cacheDir}/hr_upload_${Date.now()}_${Math.floor(Math.random() * 100000)}.tmp`;
        tmpFile = fileIo.openSync(
          tmpPath,
          fileIo.OpenMode.READ_WRITE | fileIo.OpenMode.CREATE | fileIo.OpenMode.TRUNC
        );
        const chunkBuf = new ArrayBuffer(Math.min(STREAM_CHUNK_BYTES, stat.size));
        let offset = 0;
        while (offset < stat.size) {
          const toRead = Math.min(chunkBuf.byteLength, stat.size - offset);
          const readBytes = fileIo.readSync(srcFile.fd, chunkBuf, { offset: offset, length: toRead });
          if (readBytes <= 0) {
            break;
          }
          fileIo.writeSync(tmpFile.fd, chunkBuf, { length: readBytes });
          offset += readBytes;
        }
        fileIo.closeSync(tmpFile);
        tmpFile = null;
        formItem = {
          name: 'file',
          contentType: 'application/octet-stream',
          remoteFileName: fileName,
          filePath: tmpPath
        };
      } else {
        const buffer = new ArrayBuffer(stat.size);
        fileIo.readSync(srcFile.fd, buffer);
        formItem = {
          name: 'file',
          contentType: 'application/octet-stream',
          remoteFileName: fileName,
          data: buffer
        };
      }

      const resp = await req.request(`${this.baseUrl(cfg)}/api/hub/file`, {
        method: http.RequestMethod.POST,
        header: {
          'Content-Type': 'multipart/form-data',
          'X-Relay-Token': cfg.token.trim()
        },
        multiFormDataList: [formItem],
        connectTimeout: 15000,
        readTimeout: 60000
      });
      return this.parseActionResponse(resp, `已发送文件到 Windows：${fileName}`);
    } catch (e) {
      return { ok: false, status: 'error', message: `读取或上传文件失败: ${JSON.stringify(e)}` };
    } finally {
      if (tmpFile) {
        try {
          fileIo.closeSync(tmpFile);
        } catch (_err) {
        }
      }
      if (srcFile) {
        try {
          fileIo.closeSync(srcFile);
        } catch (_err) {
        }
      }
      if (tmpPath.length > 0) {
        try {
          fileIo.unlinkSync(tmpPath);
        } catch (_err) {
        }
      }
      req.destroy();
    }
  }

  /**
   * Build short-lived ticket URL for Image() previews so the long-lived token never appears in URLs.
   */
  filePreviewUrl(cfg: RelayConfig, item: HubRecord): string {
    const ticket = item.download_ticket ? `?ticket=${encodeURIComponent(item.download_ticket)}` : '';
    return `${this.baseUrl(cfg)}/api/hub/file/${encodeURIComponent(item.id)}${ticket}`;
  }

  /**
   * Stream-download a remote hub file directly to a local sandbox path using X-Relay-Token header.
   */
  async downloadFileToPath(cfg: RelayConfig, itemId: string, destPath: string): Promise<boolean> {
    const req = http.createHttp();
    const partPath = `${destPath}.part`;
    let outFile: fileIo.File | null = null;
    let totalWritten = 0;
    let failed = false;
    try {
      outFile = fileIo.openSync(
        partPath,
        fileIo.OpenMode.READ_WRITE | fileIo.OpenMode.CREATE | fileIo.OpenMode.TRUNC
      );
      req.on('dataReceive', (chunk: ArrayBuffer) => {
        if (failed || !outFile) {
          return;
        }
        totalWritten += chunk.byteLength;
        if (totalWritten > MAX_HUB_FILE_BYTES) {
          failed = true;
          return;
        }
        try {
          fileIo.writeSync(outFile.fd, chunk);
        } catch (_e) {
          failed = true;
        }
      });

      const code = await req.requestInStream(
        `${this.baseUrl(cfg)}/api/hub/file/${encodeURIComponent(itemId)}`,
        {
          method: http.RequestMethod.GET,
          header: {
            'X-Relay-Token': cfg.token.trim()
          },
          connectTimeout: 15000,
          readTimeout: 60000
        }
      );

      if (outFile) {
        fileIo.closeSync(outFile);
        outFile = null;
      }

      if (code === 200 && !failed && totalWritten > 0) {
        fileIo.renameSync(partPath, destPath);
        return true;
      }
      try {
        fileIo.unlinkSync(partPath);
      } catch (_e) {
      }
      return false;
    } catch (_e) {
      if (outFile) {
        try {
          fileIo.closeSync(outFile);
        } catch (_err) {
        }
      }
      try {
        fileIo.unlinkSync(partPath);
      } catch (_err) {
      }
      return false;
    } finally {
      req.off('dataReceive');
      req.destroy();
    }
  }

  async fetchHubItems(cfg: RelayConfig): Promise<HubRecord[]> {
    const data = await this.fetchSyncData(cfg);
    return data.items;
  }

  async fetchSyncData(cfg: RelayConfig): Promise<HubSyncData> {
    const req = http.createHttp();
    try {
      const resp = await req.request(`${this.baseUrl(cfg)}/api/hub`, {
        method: http.RequestMethod.GET,
        header: {
          'X-Relay-Token': cfg.token.trim()
        },
        connectTimeout: 6000,
        readTimeout: 6000
      });
      if (resp.responseCode === 200 && typeof resp.result === 'string') {
        const parsed = JSON.parse(resp.result) as Record<string, Object>;
        const items = parsed['items'] as HubRecord[];
        const otps = parsed['otps'] as OtpHistoryItem[];
        return {
          items: Array.isArray(items) ? items : [],
          otps: Array.isArray(otps) ? otps : []
        };
      }
      return { items: [], otps: [] };
    } catch (_e) {
      return { items: [], otps: [] };
    } finally {
      req.destroy();
    }
  }
}
