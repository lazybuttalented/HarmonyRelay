import { http } from '@kit.NetworkKit';
import { fileIo } from '@kit.CoreFileKit';
import {
  computeKeyFingerprint,
  decodeE2eeKey,
  decryptEncryptedFile,
  decryptJsonString,
  deriveTokenKey,
  encryptFileToTemp,
  encryptJsonString
} from './RelayCrypto';

export const MAX_HUB_FILE_BYTES: number = 100 * 1024 * 1024; // 100 MB consistent with Windows server

export interface RelayConfig {
  host: string;
  port: number;
  token: string;
  e2eeKey: string;
  deviceId: string;
  deviceName: string;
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
  errorMessage?: string;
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

interface CipherContext {
  keyBytes: Uint8Array;
  keyMode: string; // 'e2ee' | 'token'
}

export class RelayClient {
  private baseUrl(cfg: RelayConfig): string {
    return `http://${cfg.host.trim()}:${cfg.port}`;
  }

  private async resolveCipher(cfg: RelayConfig): Promise<CipherContext> {
    const qrKey = decodeE2eeKey(cfg.e2eeKey);
    if (qrKey) {
      return { keyBytes: qrKey, keyMode: 'e2ee' };
    }
    const derived = await deriveTokenKey(cfg.token);
    return { keyBytes: derived, keyMode: 'token' };
  }

  private authHeaders(
    cfg: RelayConfig,
    cipher: CipherContext,
    contentType?: string
  ): Record<string, string> {
    const h: Record<string, string> = {
      'X-Relay-Token': cfg.token.trim(),
      'X-Relay-Enc': 'aes-256-gcm',
      'X-Relay-Key-Mode': cipher.keyMode,
      'X-Relay-Device-Id': cfg.deviceId,
      'X-Relay-Device-Name': cfg.deviceName
    };
    if (contentType) {
      h['Content-Type'] = contentType;
    }
    return h;
  }

  private async decodeResponseJson(rawResult: Object, keyBytes: Uint8Array): Promise<string> {
    if (typeof rawResult !== 'string') {
      return '';
    }
    const trimmed = rawResult.trim();
    if (!trimmed) {
      return '';
    }
    try {
      const probe = JSON.parse(trimmed) as Record<string, Object>;
      if (probe['v'] === 1 && probe['alg'] === 'AES-256-GCM' && typeof probe['ct'] === 'string') {
        return await decryptJsonString(trimmed, keyBytes);
      }
    } catch (_e) {
    }
    return trimmed;
  }

  private async parseActionResponse(
    resp: http.HttpResponse,
    keyBytes: Uint8Array,
    successMsg: string
  ): Promise<RelayResult> {
    let body: ServerActionBody = {};
    try {
      const plainStr = await this.decodeResponseJson(resp.result, keyBytes);
      if (plainStr.length > 0) {
        body = JSON.parse(plainStr) as ServerActionBody;
      }
    } catch (_e) {
    }

    const isPaused =
      (resp.responseCode === 503 && (body.paused === true || body.reason === 'relay_paused')) ||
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

    if (resp.responseCode === 403) {
      return {
        ok: false,
        status: 'error',
        message: body.detail || '当前设备已被电脑端撤销信任'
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
        connectTimeout: 4000,
        readTimeout: 4000
      });
      if (resp.responseCode === 200) {
        if (cfg.e2eeKey.trim().length > 0 && typeof resp.result === 'string') {
          try {
            const info = JSON.parse(resp.result) as Record<string, Object>;
            const serverFp = typeof info['e2ee_fp'] === 'string' ? (info['e2ee_fp'] as string) : '';
            const localFp = await computeKeyFingerprint(cfg.e2eeKey);
            if (serverFp && localFp && serverFp !== localFp) {
              return {
                ok: false,
                status: 'error',
                message: '端到端密钥已变更，请前往「配对」页重新扫码'
              };
            }
          } catch (_e) {
          }
        }
        return { ok: true, status: 'accepted', message: '已连接家庭局域网 Windows 端（端到端加密）' };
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
      const cipher = await this.resolveCipher(cfg);
      const plainJson = JSON.stringify({
        text,
        code,
        sender,
        allow_bare_code: true
      });
      const encBody = await encryptJsonString(plainJson, cipher.keyBytes);
      const resp = await req.request(`${this.baseUrl(cfg)}/api/otp`, {
        method: http.RequestMethod.POST,
        header: this.authHeaders(cfg, cipher, 'application/json'),
        extraData: encBody,
        connectTimeout: 6000,
        readTimeout: 6000
      });
      return await this.parseActionResponse(resp, cipher.keyBytes, `验证码已加密发送到电脑：${code || '已识别'}`);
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
      const cipher = await this.resolveCipher(cfg);
      const encBody = await encryptJsonString(JSON.stringify({ text, title }), cipher.keyBytes);
      const resp = await req.request(`${this.baseUrl(cfg)}/api/hub/text`, {
        method: http.RequestMethod.POST,
        header: this.authHeaders(cfg, cipher, 'application/json'),
        extraData: encBody,
        connectTimeout: 6000,
        readTimeout: 6000
      });
      return await this.parseActionResponse(resp, cipher.keyBytes, '中转站文本已加密同步到 Windows');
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
    let encTmpPath: string = '';
    try {
      srcFile = await fileIo.open(uri, fileIo.OpenMode.READ_ONLY);
      const size: number = (await fileIo.stat(srcFile.fd)).size;
      if (size <= 0) {
        return { ok: false, status: 'error', message: '空文件无法发送' };
      }
      if (size > MAX_HUB_FILE_BYTES) {
        const limitMb = Math.floor(MAX_HUB_FILE_BYTES / (1024 * 1024));
        return { ok: false, status: 'error', message: `文件超过 ${limitMb} MB 上限，无法发送` };
      }

      const parts = uri.split('/');
      const rawName = parts.length > 0 ? decodeURIComponent(parts[parts.length - 1]) : 'harmony_file.bin';
      const fileName = rawName.length > 0 ? rawName : 'harmony_file.bin';

      const cipher = await this.resolveCipher(cfg);
      if (!cacheDir) {
        return { ok: false, status: 'error', message: '缺少缓存目录，无法分块加密上传' };
      }

      // Encrypt file into 1 MB HRENC1 AES-256-GCM frames on sandbox disk (zero full-file RAM spike)
      encTmpPath = `${cacheDir}/hr_enc_up_${Date.now()}_${Math.floor(Math.random() * 100000)}.bin`;
      await encryptFileToTemp(srcFile.fd, size, encTmpPath, cipher.keyBytes);

      const resp = await req.request(`${this.baseUrl(cfg)}/api/hub/file`, {
        method: http.RequestMethod.POST,
        header: this.authHeaders(cfg, cipher, 'multipart/form-data'),
        multiFormDataList: [
          {
            name: 'file',
            contentType: 'application/octet-stream',
            remoteFileName: fileName,
            filePath: encTmpPath
          }
        ],
        connectTimeout: 15000,
        readTimeout: 60000
      });
      return await this.parseActionResponse(resp, cipher.keyBytes, `已加密发送文件到 Windows：${fileName}`);
    } catch (e) {
      return { ok: false, status: 'error', message: `读取或上传文件失败: ${JSON.stringify(e)}` };
    } finally {
      if (srcFile) {
        try {
          await fileIo.close(srcFile);
        } catch (_err) {
        }
      }
      if (encTmpPath.length > 0) {
        try {
          await fileIo.unlink(encTmpPath);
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
   * Stream-download an encrypted hub file (HRENC1) using X-Relay-Token + AES-256-GCM and decrypt chunk-by-chunk to destPath.
   */
  async downloadFileToPath(cfg: RelayConfig, itemId: string, destPath: string): Promise<boolean> {
    const req = http.createHttp();
    const encPartPath = `${destPath}.enc.part`;
    const plainPartPath = `${destPath}.plain.part`;
    let outFile: fileIo.File | null = null;
    let totalWritten = 0;
    let failed = false;
    try {
      const cipher = await this.resolveCipher(cfg);
      outFile = fileIo.openSync(
        encPartPath,
        fileIo.OpenMode.READ_WRITE | fileIo.OpenMode.CREATE | fileIo.OpenMode.TRUNC
      );
      req.on('dataReceive', (chunk: ArrayBuffer) => {
        if (failed || !outFile) {
          return;
        }
        totalWritten += chunk.byteLength;
        if (totalWritten > MAX_HUB_FILE_BYTES + 2 * 1024 * 1024) {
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
          header: this.authHeaders(cfg, cipher),
          connectTimeout: 15000,
          readTimeout: 60000
        }
      );

      if (outFile) {
        fileIo.closeSync(outFile);
        outFile = null;
      }

      if (code !== 200 || failed || totalWritten <= 0) {
        return false;
      }

      const decryptedOk = await decryptEncryptedFile(encPartPath, plainPartPath, cipher.keyBytes);
      if (decryptedOk) {
        fileIo.renameSync(plainPartPath, destPath);
        return true;
      }
      return false;
    } catch (_e) {
      return false;
    } finally {
      if (outFile) {
        try {
          fileIo.closeSync(outFile);
        } catch (_err) {
        }
      }
      for (const p of [encPartPath, plainPartPath]) {
        try {
          fileIo.unlinkSync(p);
        } catch (_err) {
        }
      }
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
      const cipher = await this.resolveCipher(cfg);
      const resp = await req.request(`${this.baseUrl(cfg)}/api/hub`, {
        method: http.RequestMethod.GET,
        header: this.authHeaders(cfg, cipher),
        connectTimeout: 6000,
        readTimeout: 6000
      });
      if (resp.responseCode === 200) {
        const plainStr = await this.decodeResponseJson(resp.result, cipher.keyBytes);
        if (plainStr.length > 0) {
          const parsed = JSON.parse(plainStr) as Record<string, Object>;
          const items = parsed['items'] as HubRecord[];
          const otps = parsed['otps'] as OtpHistoryItem[];
          return {
            items: Array.isArray(items) ? items : [],
            otps: Array.isArray(otps) ? otps : []
          };
        }
      }
      if (resp.responseCode === 401) {
        return { items: [], otps: [], errorMessage: '安全口令不正确，请重新扫码配对' };
      }
      if (resp.responseCode === 403) {
        return { items: [], otps: [], errorMessage: '当前设备已被电脑端撤销信任' };
      }
      return { items: [], otps: [], errorMessage: `同步失败 (HTTP ${resp.responseCode})` };
    } catch (_e) {
      return { items: [], otps: [], errorMessage: '加密数据解密失败，请前往「配对」页重新扫码' };
    } finally {
      req.destroy();
    }
  }
}
