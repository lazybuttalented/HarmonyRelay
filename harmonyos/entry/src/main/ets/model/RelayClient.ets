import { http } from '@kit.NetworkKit';
import { fileIo } from '@kit.CoreFileKit';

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

export interface RelayResult {
  ok: boolean;
  message: string;
}

export class RelayClient {
  private baseUrl(cfg: RelayConfig): string {
    return `http://${cfg.host.trim()}:${cfg.port}`;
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
        return { ok: true, message: '已连接家庭局域网 Windows 端' };
      }
      return { ok: false, message: `连接异常 (HTTP ${resp.responseCode})` };
    } catch (e) {
      return { ok: false, message: `无法连接电脑，请检查同一 Wi-Fi 与防火墙` };
    } finally {
      req.destroy();
    }
  }

  async sendOtp(cfg: RelayConfig, text: string, code: string = '', sender: string = ''): Promise<RelayResult> {
    if (!cfg.enabled) {
      return { ok: false, message: '转发总开关已关闭' };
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
      if (resp.responseCode === 200) {
        return { ok: true, message: `验证码已弹出到电脑底部：${code || '已识别'}` };
      }
      if (resp.responseCode === 401) {
        return { ok: false, message: '安全口令 (Token) 不正确，请扫码重新配对' };
      }
      return { ok: false, message: `发送失败 (HTTP ${resp.responseCode})` };
    } catch (_e) {
      return { ok: false, message: '网络请求失败，请确认 Windows 端正在运行' };
    } finally {
      req.destroy();
    }
  }

  async sendHubText(cfg: RelayConfig, text: string, title: string = ''): Promise<RelayResult> {
    if (!cfg.enabled) {
      return { ok: false, message: '转发总开关已关闭' };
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
      if (resp.responseCode === 200) {
        return { ok: true, message: '中转站文本已同步到 Windows' };
      }
      return { ok: false, message: `同步失败 (HTTP ${resp.responseCode})` };
    } catch (_e) {
      return { ok: false, message: '同步异常，请检查局域网连接' };
    } finally {
      req.destroy();
    }
  }

  async sendFileUri(cfg: RelayConfig, uri: string): Promise<RelayResult> {
    if (!cfg.enabled) {
      return { ok: false, message: '转发总开关已关闭' };
    }
    const req = http.createHttp();
    let file: fileIo.File | null = null;
    try {
      file = fileIo.openSync(uri, fileIo.OpenMode.READ_ONLY);
      const stat = fileIo.statSync(file.fd);
      const buffer = new ArrayBuffer(stat.size);
      fileIo.readSync(file.fd, buffer);

      const parts = uri.split('/');
      const rawName = parts.length > 0 ? decodeURIComponent(parts[parts.length - 1]) : 'harmony_file.bin';
      const fileName = rawName.length > 0 ? rawName : 'harmony_file.bin';

      const resp = await req.request(`${this.baseUrl(cfg)}/api/hub/file`, {
        method: http.RequestMethod.POST,
        header: {
          'Content-Type': 'multipart/form-data',
          'X-Relay-Token': cfg.token.trim()
        },
        multiFormDataList: [
          {
            name: 'file',
            contentType: 'application/octet-stream',
            remoteFileName: fileName,
            data: buffer
          }
        ],
        connectTimeout: 15000,
        readTimeout: 30000
      });
      if (resp.responseCode === 200) {
        return { ok: true, message: `已发送文件到 Windows：${fileName}` };
      }
      return { ok: false, message: `文件上传失败 (HTTP ${resp.responseCode})` };
    } catch (e) {
      return { ok: false, message: `读取或上传文件失败: ${JSON.stringify(e)}` };
    } finally {
      if (file) {
        try {
          fileIo.closeSync(file);
        } catch (_err) {
        }
      }
      req.destroy();
    }
  }

  fileUrl(cfg: RelayConfig, itemId: string): string {
    return `${this.baseUrl(cfg)}/api/hub/file/${encodeURIComponent(itemId)}?token=${encodeURIComponent(cfg.token.trim())}`;
  }

  async downloadFileBytes(cfg: RelayConfig, itemId: string): Promise<ArrayBuffer | null> {
    const req = http.createHttp();
    try {
      const resp = await req.request(this.fileUrl(cfg, itemId), {
        method: http.RequestMethod.GET,
        expectDataType: http.HttpDataType.ARRAY_BUFFER,
        connectTimeout: 15000,
        readTimeout: 60000
      });
      if (resp.responseCode === 200 && resp.result instanceof ArrayBuffer) {
        return resp.result;
      }
      return null;
    } catch (_e) {
      return null;
    } finally {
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
