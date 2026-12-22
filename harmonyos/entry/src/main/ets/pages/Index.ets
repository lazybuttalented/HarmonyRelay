import { deviceInfo, pasteboard } from '@kit.BasicServicesKit';
import { preferences, unifiedDataChannel, uniformTypeDescriptor } from '@kit.ArkData';
import { photoAccessHelper } from '@kit.MediaLibraryKit';
import { fileIo, fileUri, picker } from '@kit.CoreFileKit';
import { scanBarcode, scanCore } from '@kit.ScanKit';
import { common, Want, wantConstant } from '@kit.AbilityKit';
import { extractOtp } from '../model/OtpParser';
import { discoverLanPcs } from '../model/LanDiscovery';
import { backgroundRelay } from '../model/BackgroundRelay';
import { HubRecord, OtpHistoryItem, RelayClient, RelayConfig } from '../model/RelayClient';
import { ensureNotificationPermission } from '../model/SystemNotifier';

const PREF_NAME = 'harmony_relay_prefs';

interface PendingNotifPayload {
  action?: string;
  itemId?: string;
  text?: string;
}

@Entry
@Component
struct Index {
  @State currentTab: number = 0;
  @State host: string = '';
  @State portText: string = '19876';
  @State token: string = '';
  @State e2eeKey: string = '';
  @State deviceId: string = '';
  @State relayEnabled: boolean = true;
  @State connected: boolean = false;
  @State statusText: string = '请先前往「配对」页扫码或填写电脑 IP';
  @State manualOtpText: string = '';
  @State manualHubText: string = '';
  @State hubItems: HubRecord[] = [];
  @State otpItems: OtpHistoryItem[] = [];
  @State isDragOver: boolean = false;
  @State previewImageUrl: string = '';

  @StorageLink('pendingSharedText') @Watch('onIncomingShare') pendingSharedText: string = '';
  @StorageLink('pendingSharedUri') @Watch('onIncomingShare') pendingSharedUri: string = '';
  @StorageLink('pendingNotifAction') @Watch('onIncomingNotifAction') pendingNotifAction: string = '';
  @StorageLink('bgSyncVersion') @Watch('onBgSyncUpdated') bgSyncVersion: number = 0;
  @StorageProp('topAvoidVp') topAvoidVp: number = 38;
  @StorageProp('bottomAvoidVp') bottomAvoidVp: number = 22;

  private client: RelayClient = new RelayClient();
  private pref: preferences.Preferences | null = null;
  private tabsController: TabsController = new TabsController();
  private pushedDataHubIds: Set<string> = new Set();

  private getHostCtx(): common.UIAbilityContext {
    return this.getUIContext().getHostContext() as common.UIAbilityContext;
  }

  async aboutToAppear(): Promise<void> {
    await this.loadPrefs();
    ensureNotificationPermission(this.getHostCtx());
    if (this.host.trim()) {
      this.statusText = '正在连接家庭局域网...';
      const res = await this.client.ping(this.currentConfig());
      this.connected = res.ok;
      this.statusText = res.message;
      if (res.ok) {
        await this.refreshAll();
      } else if (this.token.trim()) {
        // PC's LAN IP may have changed via DHCP — seamlessly rediscover via UDP broadcast
        await this.tryAutoDiscoverPc(true);
      }
    } else if (this.token.trim()) {
      await this.tryAutoDiscoverPc(true);
    } else {
      this.connected = false;
      this.statusText = '未配对：请前往「配对」页扫码连接电脑';
    }
    await this.onIncomingShare();
    await this.onIncomingNotifAction();
  }

  private async tryAutoDiscoverPc(silent: boolean): Promise<void> {
    this.statusText = '正在局域网自动发现电脑...';
    const pcs = await discoverLanPcs(this.token, this.host, 1800);
    if (pcs.length === 0) {
      if (!silent) {
        this.statusText = '未在局域网发现电脑（请确认同一 Wi-Fi 且电脑已放行 UDP 19877）';
      }
      return;
    }
    const target = pcs[0];
    this.host = target.ip;
    this.portText = String(target.port);
    await this.savePrefs();
    const res = await this.client.ping(this.currentConfig());
    this.connected = res.ok;
    if (res.ok) {
      this.statusText = `已自动发现并连接 ${target.deviceName} (${target.ip}:${target.port})`;
      await this.refreshAll();
    } else {
      this.statusText = res.message;
    }
  }

  aboutToDisappear(): void {
  }

  private async onBgSyncUpdated(): Promise<void> {
    if (this.relayEnabled && this.host.trim() && this.token.trim()) {
      const data = await this.client.fetchSyncData(this.currentConfig());
      if (!data.errorMessage) {
        this.connected = true;
        this.hubItems = data.items;
        this.otpItems = data.otps;
      }
    }
  }

  private async onIncomingNotifAction(): Promise<void> {
    const raw = this.pendingNotifAction;
    if (!raw) {
      return;
    }
    this.pendingNotifAction = '';
    try {
      const payload = JSON.parse(raw) as PendingNotifPayload;
      const action = payload.action || '';
      const itemId = payload.itemId || '';
      const text = payload.text || '';

      if (action === 'copy' && text.length > 0) {
        await this.copyToPhoneClipboard(text);
        this.statusText = '已复制电脑发来的文本';
        return;
      }

      if (action === 'open' && itemId.length > 0) {
        let target = this.hubItems.find((x: HubRecord) => x.id === itemId);
        if (!target) {
          await this.refreshAll();
          target = this.hubItems.find((x: HubRecord) => x.id === itemId);
        }
        if (target) {
          this.currentTab = 1;
          this.tabsController.changeIndex(1);
          if (target.kind === 'image') {
            this.previewImageUrl = this.client.filePreviewUrl(this.currentConfig(), target);
          } else {
            await this.openFileWithExternalApp(target);
          }
        }
        return;
      }

      if (action === 'view') {
        this.currentTab = 1;
        this.tabsController.changeIndex(1);
      }
    } catch (_e) {
    }
  }

  private async insertIntoDataHub(item: HubRecord): Promise<void> {
    if (!item.text) {
      this.statusText = '文本可直接写入 DataHub，附件请长按卡片拖入右上角中转站';
      return;
    }
    try {
      const plain = new unifiedDataChannel.PlainText();
      plain.textContent = item.text;
      plain.abstract = item.title;
      const uData = new unifiedDataChannel.UnifiedData(plain);
      const options: unifiedDataChannel.Options = {
        intention: unifiedDataChannel.Intention.DATA_HUB
      };
      await unifiedDataChannel.insertData(options, uData);
      this.pushedDataHubIds.add(item.id);
      this.statusText = '已写入系统 DataHub（也可长按卡片直接拖入右上角中转站）';
    } catch (e) {
      this.statusText = `写入 DataHub 失败，请长按卡片拖入右上角中转站: ${JSON.stringify(e)}`;
    }
  }

  private async loadPrefs(): Promise<void> {
    try {
      const ctx = this.getHostCtx();
      this.pref = await preferences.getPreferences(ctx, PREF_NAME);
      this.host = (await this.pref.get('host', '')) as string;
      this.portText = (await this.pref.get('portText', '19876')) as string;
      this.token = (await this.pref.get('token', '')) as string;
      this.e2eeKey = (await this.pref.get('e2eeKey', '')) as string;
      this.relayEnabled = (await this.pref.get('relayEnabled', true)) as boolean;
      let storedId = (await this.pref.get('deviceId', '')) as string;
      if (!storedId) {
        storedId = `hm_${Date.now().toString(36)}_${Math.floor(Math.random() * 1000000).toString(36)}`;
        await this.pref.put('deviceId', storedId);
        await this.pref.flush();
      }
      this.deviceId = storedId;
    } catch (_e) {
    }
  }

  private async savePrefs(): Promise<void> {
    if (!this.pref) {
      return;
    }
    try {
      await this.pref.put('host', this.host.trim());
      await this.pref.put('portText', this.portText.trim());
      await this.pref.put('token', this.token.trim());
      await this.pref.put('e2eeKey', this.e2eeKey.trim());
      await this.pref.put('relayEnabled', this.relayEnabled);
      await this.pref.flush();
      await backgroundRelay.reloadFromPrefs();
    } catch (_e) {
    }
  }

  private currentConfig(): RelayConfig {
    const devName = deviceInfo.marketName || deviceInfo.productModel || 'HarmonyOS 手机';
    return {
      host: this.host,
      port: Number(this.portText) || 19876,
      token: this.token,
      e2eeKey: this.e2eeKey,
      deviceId: this.deviceId || 'harmony_device',
      deviceName: devName,
      enabled: this.relayEnabled
    };
  }

  private async refreshAll(): Promise<void> {
    const data = await backgroundRelay.pollOnce();
    if (!data) {
      const direct = await this.client.fetchSyncData(this.currentConfig());
      if (direct.errorMessage) {
        this.connected = false;
        this.statusText = direct.errorMessage;
        return;
      }
      for (const item of direct.items) {
        backgroundRelay.markKnownId(item.id);
      }
      this.hubItems = direct.items;
      this.otpItems = direct.otps;
      return;
    }
    if (data.errorMessage) {
      this.connected = false;
      this.statusText = data.errorMessage;
      return;
    }
    this.hubItems = data.items;
    this.otpItems = data.otps;
  }

  private async onIncomingShare(): Promise<void> {
    if (!this.relayEnabled) {
      return;
    }
    if (this.pendingSharedText) {
      const txt = this.pendingSharedText;
      this.pendingSharedText = '';
      this.currentTab = 1;
      this.tabsController.changeIndex(1);
      const r = await this.client.sendHubText(this.currentConfig(), txt, '系统分享文本');
      this.statusText = r.message;
      if (r.ok) {
        await this.refreshAll();
      }
    }
    if (this.pendingSharedUri) {
      const uri = this.pendingSharedUri;
      this.pendingSharedUri = '';
      this.currentTab = 1;
      this.tabsController.changeIndex(1);
      const r = await this.client.sendFileUri(this.currentConfig(), uri, this.getHostCtx().cacheDir);
      this.statusText = r.message;
      if (r.ok) {
        await this.refreshAll();
      }
    }
  }

  private async scanWindowsQr(): Promise<void> {
    try {
      const ctx = this.getHostCtx();
      const result = await scanBarcode.startScanForResult(ctx, {
        scanTypes: [scanCore.ScanType.QR_CODE],
        enableMultiMode: false,
        enableAlbum: true
      });
      const raw = (result.originalValue || '').trim();
      const match = raw.match(/^https?:\/\/([^:/]+):(\d+)\/?(?:\?([^\s]+))?/i);
      if (!match) {
        this.statusText = '未识别到有效的 HarmonyRelay 配对二维码';
        return;
      }
      this.host = match[1];
      this.portText = match[2];
      const queryStr = match[3] || '';
      if (queryStr) {
        const pairs = queryStr.split('&');
        for (const pair of pairs) {
          const eqIdx = pair.indexOf('=');
          if (eqIdx <= 0) {
            continue;
          }
          const key = pair.substring(0, eqIdx).trim().toLowerCase();
          const val = decodeURIComponent(pair.substring(eqIdx + 1).trim());
          if (key === 'token' && val) {
            this.token = val;
          } else if (key === 'k' && val) {
            this.e2eeKey = val;
          }
        }
      }
      await this.savePrefs();
      const pingRes = await this.client.ping(this.currentConfig());
      this.connected = pingRes.ok;
      const encTag = this.e2eeKey ? ' · 已启用端到端加密' : '';
      this.statusText = pingRes.ok ? `扫码配对成功 (${this.host}:${this.portText}${encTag})` : pingRes.message;
      if (pingRes.ok) {
        await this.refreshAll();
      }
    } catch (_e) {
      this.statusText = '已取消扫码';
    }
  }

  private async handleClipboardOtp(): Promise<void> {
    if (!this.relayEnabled) {
      this.statusText = '转发总开关已关闭，请先在「设置」中开启';
      return;
    }
    try {
      const systemBoard = pasteboard.getSystemPasteboard();
      const data = await systemBoard.getData();
      const text = data.getPrimaryText() || '';
      const parsed = extractOtp(text, true);
      if (!parsed) {
        this.statusText = '剪贴板内容非验证码，已留在手机端';
        return;
      }
      const res = await this.client.sendOtp(this.currentConfig(), parsed.rawText, parsed.code, parsed.sender);
      this.statusText = res.message;
      if (res.ok) {
        await this.refreshAll();
      }
    } catch (e) {
      this.statusText = `读取剪贴板失败: ${JSON.stringify(e)}`;
    }
  }

  private async handleManualOtpSend(): Promise<void> {
    const raw = this.manualOtpText.trim();
    if (!raw) {
      return;
    }
    const parsed = extractOtp(raw, true);
    if (!parsed) {
      this.statusText = '未识别到验证码，普通内容已留在手机';
      return;
    }
    const res = await this.client.sendOtp(this.currentConfig(), parsed.rawText, parsed.code, parsed.sender);
    this.statusText = res.message;
    if (res.ok) {
      this.manualOtpText = '';
      await this.refreshAll();
    }
  }

  private async pickAndSendPhotos(): Promise<void> {
    try {
      const photoPicker = new photoAccessHelper.PhotoViewPicker();
      const res = await photoPicker.select({
        MIMEType: photoAccessHelper.PhotoViewMIMETypes.IMAGE_TYPE,
        maxSelectNumber: 5
      });
      if (!res.photoUris || res.photoUris.length === 0) {
        return;
      }
      const cacheDir = this.getHostCtx().cacheDir;
      let okCount = 0;
      let pausedMsg = '';
      let failMsg = '';
      for (const uri of res.photoUris) {
        const r = await this.client.sendFileUri(this.currentConfig(), uri, cacheDir);
        if (r.ok) {
          okCount++;
        } else if (r.status === 'paused') {
          pausedMsg = r.message;
          break;
        } else {
          failMsg = r.message;
        }
      }
      if (pausedMsg) {
        this.statusText = pausedMsg;
      } else if (okCount > 0 && failMsg) {
        this.statusText = `已发送 ${okCount} 张图片，部分失败：${failMsg}`;
      } else if (okCount > 0) {
        this.statusText = `已发送 ${okCount} 张图片到 Windows`;
      } else if (failMsg) {
        this.statusText = failMsg;
      }
      if (okCount > 0) {
        await this.refreshAll();
      }
    } catch (_e) {
      this.statusText = '取消选择图片';
    }
  }

  private async pickAndSendFiles(): Promise<void> {
    try {
      const ctx = this.getHostCtx();
      const docPicker = new picker.DocumentViewPicker(ctx);
      const uris = await docPicker.select({ maxSelectNumber: 5 });
      if (!uris || uris.length === 0) {
        return;
      }
      const cacheDir = ctx.cacheDir;
      let okCount = 0;
      let pausedMsg = '';
      let failMsg = '';
      for (const uri of uris) {
        const r = await this.client.sendFileUri(this.currentConfig(), uri, cacheDir);
        if (r.ok) {
          okCount++;
        } else if (r.status === 'paused') {
          pausedMsg = r.message;
          break;
        } else {
          failMsg = r.message;
        }
      }
      if (pausedMsg) {
        this.statusText = pausedMsg;
      } else if (okCount > 0 && failMsg) {
        this.statusText = `已发送 ${okCount} 个文件，部分失败：${failMsg}`;
      } else if (okCount > 0) {
        this.statusText = `已发送 ${okCount} 个文件到 Windows`;
      } else if (failMsg) {
        this.statusText = failMsg;
      }
      if (okCount > 0) {
        await this.refreshAll();
      }
    } catch (_e) {
      this.statusText = '取消选择文件';
    }
  }

  private async handleSuperHubDrop(event: DragEvent): Promise<void> {
    this.isDragOver = false;
    if (!this.relayEnabled) {
      this.statusText = '总开关已关闭，未发送到电脑';
      return;
    }
    try {
      const uData = event.getData();
      if (!uData) {
        this.statusText = '未检测到拖入的超级中转站数据';
        return;
      }
      const records = uData.getRecords();
      const cacheDir = this.getHostCtx().cacheDir;
      let acceptedCount = 0;
      let pausedCount = 0;
      let failedCount = 0;
      let lastError = '';
      for (const rec of records) {
        const rType = rec.getType();
        if (rType === uniformTypeDescriptor.UniformDataType.PLAIN_TEXT) {
          const plain = rec as unifiedDataChannel.PlainText;
          if (plain.textContent) {
            const res = await this.client.sendHubText(this.currentConfig(), plain.textContent, '超级中转站文本');
            if (res.ok) {
              acceptedCount++;
            } else if (res.status === 'paused') {
              pausedCount++;
              lastError = res.message;
              break;
            } else {
              failedCount++;
              lastError = res.message;
            }
          }
        } else if (rType === uniformTypeDescriptor.UniformDataType.HYPERLINK) {
          const link = rec as unifiedDataChannel.Hyperlink;
          if (link.url) {
            const res = await this.client.sendHubText(this.currentConfig(), link.url, link.description || '超级中转站链接');
            if (res.ok) {
              acceptedCount++;
            } else if (res.status === 'paused') {
              pausedCount++;
              lastError = res.message;
              break;
            } else {
              failedCount++;
              lastError = res.message;
            }
          }
        } else if (
          rType === uniformTypeDescriptor.UniformDataType.IMAGE ||
          rType === uniformTypeDescriptor.UniformDataType.FILE
        ) {
          const fileRec = rec as unifiedDataChannel.File;
          if (fileRec.uri) {
            const res = await this.client.sendFileUri(this.currentConfig(), fileRec.uri, cacheDir);
            if (res.ok) {
              acceptedCount++;
            } else if (res.status === 'paused') {
              pausedCount++;
              lastError = res.message;
              break;
            } else {
              failedCount++;
              lastError = res.message;
            }
          }
        }
      }
      if (pausedCount > 0) {
        this.statusText = lastError || '电脑端已暂停接收，未同步内容';
      } else if (acceptedCount > 0 && failedCount > 0) {
        this.statusText = `已同步 ${acceptedCount} 条，${failedCount} 条失败（${lastError}）`;
      } else if (acceptedCount > 0) {
        this.statusText = `已将 ${acceptedCount} 条中转站内容同步到 Windows`;
      } else if (failedCount > 0) {
        this.statusText = `同步失败：${lastError}`;
      } else {
        this.statusText = '暂未识别该格式，请使用下方“发图片 / 发文件”';
      }
      if (acceptedCount > 0) {
        await this.refreshAll();
      }
    } catch (e) {
      this.statusText = `解析中转站拖放失败: ${JSON.stringify(e)}`;
    }
  }

  private async saveImageToGallery(item: HubRecord): Promise<void> {
    this.statusText = `正在下载并保存到相册：${item.file_name}...`;
    const ctx = this.getHostCtx();
    const tmpPath = `${ctx.cacheDir}/gallery_${item.id}.tmp`;
    try {
      const ok = await this.client.downloadFileToPath(this.currentConfig(), item.id, tmpPath);
      if (!ok) {
        this.statusText = '图片下载失败，请检查同一 Wi-Fi 连接';
        return;
      }
      const dotIdx = item.file_name.lastIndexOf('.');
      const rawExt = dotIdx >= 0 ? item.file_name.substring(dotIdx + 1).toLowerCase() : 'jpg';
      const ext = ['jpg', 'jpeg', 'png', 'webp', 'gif', 'bmp'].includes(rawExt) ? rawExt : 'jpg';

      const phHelper = photoAccessHelper.getPhotoAccessHelper(ctx);
      const assetUri = await phHelper.createAsset(photoAccessHelper.PhotoType.IMAGE, ext);
      const srcFile = fileIo.openSync(tmpPath, fileIo.OpenMode.READ_ONLY);
      const dstFile = fileIo.openSync(assetUri, fileIo.OpenMode.READ_WRITE | fileIo.OpenMode.CREATE);
      try {
        const stat = fileIo.statSync(srcFile.fd);
        const buf = new ArrayBuffer(Math.min(1024 * 1024, Math.max(1, stat.size)));
        let offset = 0;
        while (offset < stat.size) {
          const n = fileIo.readSync(srcFile.fd, buf, { offset: offset, length: Math.min(buf.byteLength, stat.size - offset) });
          if (n <= 0) {
            break;
          }
          fileIo.writeSync(dstFile.fd, buf, { length: n });
          offset += n;
        }
      } finally {
        fileIo.closeSync(dstFile);
        fileIo.closeSync(srcFile);
      }
      this.statusText = `已保存到手机相册：${item.file_name}`;
    } catch (e) {
      this.statusText = `保存相册失败: ${JSON.stringify(e)}`;
    } finally {
      try {
        fileIo.unlinkSync(tmpPath);
      } catch (_err) {
      }
    }
  }

  private guessMimeType(fileName: string): string {
    const dot = fileName.lastIndexOf('.');
    const ext = dot >= 0 ? fileName.substring(dot + 1).toLowerCase() : '';
    const map: Record<string, string> = {
      'mp4': 'video/mp4',
      'mov': 'video/quicktime',
      'mkv': 'video/x-matroska',
      'avi': 'video/x-msvideo',
      'webm': 'video/webm',
      'm4v': 'video/mp4',
      '3gp': 'video/3gpp',
      'mp3': 'audio/mpeg',
      'm4a': 'audio/mp4',
      'wav': 'audio/wav',
      'flac': 'audio/flac',
      'pdf': 'application/pdf',
      'txt': 'text/plain',
      'doc': 'application/msword',
      'docx': 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
      'xls': 'application/vnd.ms-excel',
      'xlsx': 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
      'ppt': 'application/vnd.ms-powerpoint',
      'pptx': 'application/vnd.openxmlformats-officedocument.presentationml.presentation',
      'zip': 'application/zip'
    };
    return map[ext] || '*/*';
  }

  private isVideoFile(fileName: string): boolean {
    const dot = fileName.lastIndexOf('.');
    const ext = dot >= 0 ? fileName.substring(dot + 1).toLowerCase() : '';
    return ['mp4', 'mov', 'mkv', 'avi', 'webm', 'm4v', '3gp'].includes(ext);
  }

  private async openFileWithExternalApp(item: HubRecord): Promise<void> {
    this.statusText = `正在准备打开：${item.file_name}...`;
    try {
      const ctx = this.getHostCtx();
      const safeName = (item.file_name || 'file.bin').replace(/[\\/:*?"<>|]/g, '_');
      const localPath = `${ctx.cacheDir}/${item.id}_${safeName}`;

      let needDownload = true;
      try {
        if (fileIo.accessSync(localPath)) {
          const st = fileIo.statSync(localPath);
          if (st.size > 0) {
            needDownload = false;
          }
        }
      } catch (_e) {
      }

      if (needDownload) {
        const ok = await this.client.downloadFileToPath(this.currentConfig(), item.id, localPath);
        if (!ok) {
          this.statusText = '文件下载失败，请检查同一 Wi-Fi 连接';
          return;
        }
      }

      const uri = fileUri.getUriFromPath(localPath);
      const mime = this.guessMimeType(item.file_name);
      const want: Want = {
        action: 'ohos.want.action.viewData',
        uri: uri,
        type: mime,
        flags: wantConstant.Flags.FLAG_AUTH_READ_URI_PERMISSION | wantConstant.Flags.FLAG_AUTH_WRITE_URI_PERMISSION
      };
      await ctx.startAbility(want);
      this.statusText = `已调用外部应用打开：${item.file_name}`;
    } catch (e) {
      this.statusText = `未找到可打开该文件的应用，可先点「保存到文件」: ${JSON.stringify(e)}`;
    }
  }

  private async saveFileToDevice(item: HubRecord): Promise<void> {
    this.statusText = `正在下载文件：${item.file_name}...`;
    const ctx = this.getHostCtx();
    const tmpPath = `${ctx.cacheDir}/save_${item.id}.tmp`;
    try {
      const ok = await this.client.downloadFileToPath(this.currentConfig(), item.id, tmpPath);
      if (!ok) {
        this.statusText = '文件下载失败，请检查同一 Wi-Fi 连接';
        return;
      }
      const docPicker = new picker.DocumentViewPicker(ctx);
      const saveOpt = new picker.DocumentSaveOptions();
      saveOpt.newFileNames = [item.file_name || 'download.bin'];
      const uris = await docPicker.save(saveOpt);
      if (!uris || uris.length === 0) {
        this.statusText = '已取消保存';
        return;
      }
      const srcFile = fileIo.openSync(tmpPath, fileIo.OpenMode.READ_ONLY);
      const dstFile = fileIo.openSync(uris[0], fileIo.OpenMode.READ_WRITE | fileIo.OpenMode.CREATE);
      try {
        const stat = fileIo.statSync(srcFile.fd);
        const buf = new ArrayBuffer(Math.min(1024 * 1024, Math.max(1, stat.size)));
        let offset = 0;
        while (offset < stat.size) {
          const n = fileIo.readSync(srcFile.fd, buf, { offset: offset, length: Math.min(buf.byteLength, stat.size - offset) });
          if (n <= 0) {
            break;
          }
          fileIo.writeSync(dstFile.fd, buf, { length: n });
          offset += n;
        }
      } finally {
        fileIo.closeSync(dstFile);
        fileIo.closeSync(srcFile);
      }
      this.statusText = `已保存到文件管理：${item.file_name}`;
    } catch (e) {
      this.statusText = `保存文件失败: ${JSON.stringify(e)}`;
    } finally {
      try {
        fileIo.unlinkSync(tmpPath);
      } catch (_err) {
      }
    }
  }

  private async copyToPhoneClipboard(text: string): Promise<void> {
    try {
      const data = pasteboard.createData(pasteboard.MIMETYPE_TEXT_PLAIN, text);
      await pasteboard.getSystemPasteboard().setData(data);
      this.statusText = '已复制到手机剪贴板';
    } catch (_e) {
    }
  }

  @Builder
  private buildPageHeader(title: string) {
    Column({ space: 6 }) {
      Row() {
        Text(title)
          .fontSize(24)
          .fontWeight(FontWeight.Bold)
          .fontColor('#141413')
          .layoutWeight(1)

        Row({ space: 5 }) {
          Circle({ width: 7, height: 7 })
            .fill(this.connected ? '#3F8E62' : '#9B948A')
          Text(this.connected ? '在线' : '离线')
            .fontSize(12)
            .fontColor(this.connected ? '#3F8E62' : '#6B655D')
            .fontWeight(FontWeight.Medium)
        }
        .padding({ left: 10, right: 10, top: 5, bottom: 5 })
        .backgroundColor('#FFFFFF')
        .border({ width: 1, color: '#E2DDD2' })
        .borderRadius(999)
      }
      .width('100%')

      Text(this.statusText)
        .fontSize(12)
        .fontColor('#6B655D')
        .width('100%')
    }
    .width('100%')
  }

  // ==================== TAB 1: 验证码一键转发 ====================
  @Builder
  private buildOtpTab() {
    Column() {
      Blank().height(this.topAvoidVp).width('100%').backgroundColor('#FAF9F5')
      Scroll() {
        Column({ space: 14 }) {
          this.buildPageHeader('验证码一键转发')

        Column({ space: 12 }) {
          Text('读取系统复制码并推送电脑')
            .fontSize(15)
            .fontWeight(FontWeight.Bold)
            .fontColor('#141413')

          Text('收到短信点击系统「复制验证码」后，轻点下方按钮即可在 Windows 底部弹出胶囊；普通信息会自动过滤留在手机。')
            .fontSize(12.5)
            .fontColor('#6B655D')
            .lineHeight(19)

          PasteButton({ text: PasteDescription.PASTE })
            .width('100%')
            .height(48)
            .backgroundColor('#D97757')
            .onClick(async (_event: ClickEvent, result: PasteButtonOnClickResult) => {
              if (result === PasteButtonOnClickResult.SUCCESS) {
                await this.handleClipboardOtp();
              }
            })

          Row({ space: 8 }) {
            TextInput({ text: this.manualOtpText, placeholder: '或粘贴完整验证码短信自动提取' })
              .layoutWeight(1)
              .backgroundColor('#F2EFE8')
              .fontColor('#141413')
              .placeholderColor('#9B948A')
              .onChange((v: string) => { this.manualOtpText = v; })

            Button('提取发送')
              .backgroundColor('#F6E7DF')
              .fontColor('#C6613F')
              .onClick(async () => { await this.handleManualOtpSend(); })
          }
        }
        .width('100%')
        .padding(16)
        .backgroundColor('#FFFFFF')
        .border({ width: 1, color: '#E2DDD2' })
        .borderRadius(14)

        // Recent OTP history
        Column({ space: 10 }) {
          Row() {
            Text('最近转发的验证码')
              .fontSize(15)
              .fontWeight(FontWeight.Bold)
              .fontColor('#141413')
              .layoutWeight(1)

            Button('刷新')
              .height(30)
              .fontSize(12)
              .backgroundColor('#F2EFE8')
              .fontColor('#141413')
              .onClick(async () => { await this.refreshAll(); })
          }
          .width('100%')

          if (this.otpItems.length === 0) {
            Text('暂无验证码记录')
              .fontSize(12.5)
              .fontColor('#9B948A')
              .padding({ top: 12, bottom: 12 })
          } else {
            ForEach(this.otpItems.slice(0, 12), (rec: OtpHistoryItem) => {
              Row({ space: 12 }) {
                Text(rec.code)
                  .fontSize(18)
                  .fontWeight(FontWeight.Bold)
                  .fontColor('#C6613F')
                  .padding({ left: 10, right: 10, top: 5, bottom: 5 })
                  .backgroundColor('#F6E7DF')
                  .borderRadius(8)

                Column({ space: 2 }) {
                  Text(rec.sender)
                    .fontSize(13.5)
                    .fontWeight(FontWeight.Medium)
                    .fontColor('#141413')
                  Text(rec.raw_text)
                    .fontSize(11.5)
                    .fontColor('#6B655D')
                    .maxLines(1)
                    .textOverflow({ overflow: TextOverflow.Ellipsis })
                }
                .layoutWeight(1)
                .alignItems(HorizontalAlign.Start)
              }
              .width('100%')
              .padding(11)
              .backgroundColor('#FAF9F5')
              .border({ width: 1, color: '#EAE5DC' })
              .borderRadius(10)
              .onClick(async () => {
                await this.copyToPhoneClipboard(rec.code);
              })
            }, (rec: OtpHistoryItem) => rec.id)
          }
        }
        .width('100%')
        .padding(16)
        .backgroundColor('#FFFFFF')
        .border({ width: 1, color: '#E2DDD2' })
        .borderRadius(14)
      }
        .padding({ top: 10, left: 16, right: 16, bottom: 20 })
      }
      .width('100%')
      .layoutWeight(1)
      .align(Alignment.TopStart)
      .backgroundColor('#FAF9F5')
    }
    .width('100%')
    .height('100%')
    .backgroundColor('#FAF9F5')
  }

  // ==================== TAB 2: 超级中转站 ====================
  @Builder
  private buildHubTab() {
    Column() {
      Blank().height(this.topAvoidVp).width('100%').backgroundColor('#FAF9F5')
      Scroll() {
        Column({ space: 14 }) {
          this.buildPageHeader('超级中转站')

        Column({ space: 12 }) {
          Column({ space: 6 }) {
            SymbolGlyph($r('sys.symbol.arrow_up_circle'))
              .fontSize(28)
              .fontColor([this.isDragOver ? '#D97757' : '#9B948A'])
            Text(this.isDragOver ? '松手立即同步到 Windows' : '把华为「超级中转站」中的文字 / 链接 / 图片拖到这里')
              .fontSize(13.5)
              .fontColor(this.isDragOver ? '#C6613F' : '#6B655D')
              .textAlign(TextAlign.Center)
              .padding({ left: 16, right: 16 })
          }
          .width('100%')
          .height(126)
          .justifyContent(FlexAlign.Center)
          .backgroundColor(this.isDragOver ? '#F6E7DF' : '#FAF9F5')
          .border({ width: 1.5, color: this.isDragOver ? '#D97757' : '#D5CFC3', style: BorderStyle.Dashed })
          .borderRadius(12)
          .allowDrop([
            uniformTypeDescriptor.UniformDataType.PLAIN_TEXT,
            uniformTypeDescriptor.UniformDataType.HYPERLINK,
            uniformTypeDescriptor.UniformDataType.IMAGE,
            uniformTypeDescriptor.UniformDataType.FILE
          ])
          .onDragEnter(() => { this.isDragOver = true; })
          .onDragLeave(() => { this.isDragOver = false; })
          .onDrop(async (event: DragEvent) => {
            await this.handleSuperHubDrop(event);
          })

          Row({ space: 10 }) {
            Button('发图片')
              .layoutWeight(1)
              .backgroundColor('#F6E7DF')
              .fontColor('#C6613F')
              .onClick(async () => { await this.pickAndSendPhotos(); })

            Button('发文件')
              .layoutWeight(1)
              .backgroundColor('#F2EFE8')
              .fontColor('#141413')
              .onClick(async () => { await this.pickAndSendFiles(); })
          }

          Row({ space: 8 }) {
            TextInput({ text: this.manualHubText, placeholder: '输入文本发送到电脑中转站' })
              .layoutWeight(1)
              .backgroundColor('#F2EFE8')
              .fontColor('#141413')
              .placeholderColor('#9B948A')
              .onChange((v: string) => { this.manualHubText = v; })

            Button('发送')
              .backgroundColor('#D97757')
              .fontColor('#FFFFFF')
              .onClick(async () => {
                if (!this.manualHubText.trim()) {
                  return;
                }
                const r = await this.client.sendHubText(this.currentConfig(), this.manualHubText);
                this.statusText = r.message;
                if (r.ok) {
                  this.manualHubText = '';
                  await this.refreshAll();
                }
              })
          }
        }
        .width('100%')
        .padding(16)
        .backgroundColor('#FFFFFF')
        .border({ width: 1, color: '#E2DDD2' })
        .borderRadius(14)

        // Bidirectional Hub History
        Column({ space: 10 }) {
          Row() {
            Text('双向中转站记录')
              .fontSize(15)
              .fontWeight(FontWeight.Bold)
              .fontColor('#141413')
              .layoutWeight(1)

            Button('刷新')
              .height(30)
              .fontSize(12)
              .backgroundColor('#F2EFE8')
              .fontColor('#141413')
              .onClick(async () => { await this.refreshAll(); })
          }
          .width('100%')

          if (this.hubItems.length === 0) {
            Text('暂无记录 · 电脑发来的内容可长按直接拖进右上角超级中转站')
              .fontSize(12.5)
              .fontColor('#9B948A')
              .padding({ top: 12, bottom: 12 })
          } else {
            ForEach(this.hubItems.slice(0, 20), (item: HubRecord) => {
              Column({ space: 6 }) {
                Row({ space: 10 }) {
                  Text(item.direction === 'pc_to_phone' ? '电脑 → 手机' : '手机 → 电脑')
                    .fontSize(11)
                    .fontColor('#D97757')
                    .fontWeight(FontWeight.Medium)
                    .flexShrink(0)
                  Text(item.title)
                    .fontSize(12)
                    .fontColor('#6B655D')
                    .layoutWeight(1)
                    .textAlign(TextAlign.End)
                    .maxLines(1)
                    .textOverflow({ overflow: TextOverflow.Ellipsis })
                    .ellipsisMode(item.kind === 'text' ? EllipsisMode.END : EllipsisMode.CENTER)
                }
                .width('100%')

                if (item.text) {
                  Text(item.text)
                    .fontSize(13.5)
                    .fontColor('#141413')
                    .maxLines(4)
                    .textOverflow({ overflow: TextOverflow.Ellipsis })
                } else if (item.kind === 'image') {
                  Image(this.client.filePreviewUrl(this.currentConfig(), item))
                    .width('100%')
                    .height(176)
                    .objectFit(ImageFit.Cover)
                    .borderRadius(10)
                    .backgroundColor('#EFECE5')
                    .onClick(() => {
                      this.previewImageUrl = this.client.filePreviewUrl(this.currentConfig(), item);
                    })
                } else if (item.file_name) {
                  Row({ space: 8 }) {
                    SymbolGlyph(this.isVideoFile(item.file_name) ? $r('sys.symbol.play_circle') : $r('sys.symbol.doc_text'))
                      .fontSize(20)
                      .fontColor(['#D97757'])
                      .flexShrink(0)
                    Text(item.file_name)
                      .fontSize(13.5)
                      .fontWeight(FontWeight.Medium)
                      .fontColor('#C6613F')
                      .layoutWeight(1)
                      .maxLines(1)
                      .textOverflow({ overflow: TextOverflow.Ellipsis })
                      .ellipsisMode(EllipsisMode.CENTER)
                  }
                  .width('100%')
                  .padding({ top: 8, bottom: 8, left: 10, right: 10 })
                  .backgroundColor('#F6E7DF')
                  .borderRadius(8)
                  .onClick(async () => {
                    await this.openFileWithExternalApp(item);
                  })
                }

                if (item.text) {
                  Row({ space: 8 }) {
                    Text('长按拖入右上角中转站')
                      .fontSize(11)
                      .fontColor('#9B948A')
                    Blank()
                    Button('写中转站')
                      .height(26)
                      .fontSize(11)
                      .backgroundColor('#F6E7DF')
                      .fontColor('#C6613F')
                      .onClick(async () => {
                        await this.insertIntoDataHub(item);
                      })
                    Button('复制')
                      .height(26)
                      .fontSize(11)
                      .backgroundColor('#F2EFE8')
                      .fontColor('#141413')
                      .onClick(async () => {
                        await this.copyToPhoneClipboard(item.text);
                      })
                  }
                  .width('100%')
                } else if (item.kind === 'image') {
                  Row({ space: 8 }) {
                    Text('点击预览大图')
                      .fontSize(11)
                      .fontColor('#9B948A')
                    Blank()
                    SaveButton({ text: SaveDescription.SAVE_IMAGE })
                      .height(28)
                      .fontSize(11)
                      .backgroundColor('#D97757')
                      .onClick(async (_event: ClickEvent, result: SaveButtonOnClickResult) => {
                        if (result === SaveButtonOnClickResult.SUCCESS) {
                          await this.saveImageToGallery(item);
                        }
                      })
                  }
                  .width('100%')
                } else if (item.file_name) {
                  Row({ space: 8 }) {
                    Text('点击文件名用其他应用打开')
                      .fontSize(11)
                      .fontColor('#9B948A')
                      .layoutWeight(1)
                      .maxLines(1)
                      .textOverflow({ overflow: TextOverflow.Ellipsis })
                    Button('保存到文件')
                      .height(28)
                      .fontSize(11)
                      .backgroundColor('#D97757')
                      .fontColor('#FFFFFF')
                      .onClick(async () => {
                        await this.saveFileToDevice(item);
                      })
                  }
                  .width('100%')
                }
              }
              .width('100%')
              .padding(12)
              .alignItems(HorizontalAlign.Start)
              .backgroundColor('#FAF9F5')
              .border({ width: 1, color: '#EAE5DC' })
              .borderRadius(10)
              .draggable(item.text.length > 0)
              .onDragStart((event: DragEvent) => {
                if (item.text) {
                  const plain = new unifiedDataChannel.PlainText();
                  plain.textContent = item.text;
                  plain.abstract = item.title;
                  event.setData(new unifiedDataChannel.UnifiedData(plain));
                }
              })
            }, (item: HubRecord) => item.id)
          }
        }
        .width('100%')
        .padding(16)
        .backgroundColor('#FFFFFF')
        .border({ width: 1, color: '#E2DDD2' })
        .borderRadius(14)
      }
        .padding({ top: 10, left: 16, right: 16, bottom: 20 })
      }
      .width('100%')
      .layoutWeight(1)
      .align(Alignment.TopStart)
      .backgroundColor('#FAF9F5')
    }
    .width('100%')
    .height('100%')
    .backgroundColor('#FAF9F5')
  }

  // ==================== TAB 3: 配对 ====================
  @Builder
  private buildPairTab() {
    Column() {
      Blank().height(this.topAvoidVp).width('100%').backgroundColor('#FAF9F5')
      Scroll() {
        Column({ space: 14 }) {
          this.buildPageHeader('配对')

        Column({ space: 12 }) {
          Text('扫码一键连接 Windows')
            .fontSize(15)
            .fontWeight(FontWeight.Bold)
            .fontColor('#141413')

          Text('打开 Windows 端 HarmonyRelay 的「配对」页，扫描屏幕上的二维码即可自动填入局域网地址与安全口令。')
            .fontSize(12.5)
            .fontColor('#6B655D')
            .lineHeight(19)

          Button('扫描 Windows 配对二维码')
            .width('100%')
            .height(46)
            .backgroundColor('#D97757')
            .fontColor('#FFFFFF')
            .onClick(async () => { await this.scanWindowsQr(); })

          Button('自动发现局域网电脑（换 IP 无感重连）')
            .width('100%')
            .height(42)
            .backgroundColor('#F6E7DF')
            .fontColor('#C6613F')
            .onClick(async () => { await this.tryAutoDiscoverPc(false); })
        }
        .width('100%')
        .padding(16)
        .backgroundColor('#FFFFFF')
        .border({ width: 1, color: '#E2DDD2' })
        .borderRadius(14)

        Column({ space: 12 }) {
          Text('手动填写家庭局域网地址')
            .fontSize(15)
            .fontWeight(FontWeight.Bold)
            .fontColor('#141413')

          Column({ space: 6 }) {
            Text('电脑局域网 IP 与端口')
              .fontSize(12)
              .fontColor('#6B655D')
            Row({ space: 8 }) {
              TextInput({ text: this.host, placeholder: '192.168.1.10' })
                .layoutWeight(2)
                .backgroundColor('#F2EFE8')
                .fontColor('#141413')
                .onChange((v: string) => { this.host = v; })

              TextInput({ text: this.portText, placeholder: '19876' })
                .layoutWeight(1)
                .type(InputType.Number)
                .backgroundColor('#F2EFE8')
                .fontColor('#141413')
                .onChange((v: string) => { this.portText = v; })
            }
          }
          .alignItems(HorizontalAlign.Start)

          Column({ space: 6 }) {
            Text('安全口令 (Token)')
              .fontSize(12)
              .fontColor('#6B655D')
            TextInput({ text: this.token, placeholder: '输入电脑端显示的 Token' })
              .width('100%')
              .backgroundColor('#F2EFE8')
              .fontColor('#141413')
              .onChange((v: string) => { this.token = v; })
          }
          .alignItems(HorizontalAlign.Start)

          Button('保存并测试连接')
            .width('100%')
            .height(44)
            .backgroundColor('#3F8E62')
            .fontColor('#FFFFFF')
            .onClick(async () => {
              await this.savePrefs();
              const r = await this.client.ping(this.currentConfig());
              this.connected = r.ok;
              this.statusText = r.message;
              if (r.ok) {
                await this.refreshAll();
              }
            })
        }
        .width('100%')
        .padding(16)
        .backgroundColor('#FFFFFF')
        .border({ width: 1, color: '#E2DDD2' })
        .borderRadius(14)
      }
        .padding({ top: 10, left: 16, right: 16, bottom: 20 })
      }
      .width('100%')
      .layoutWeight(1)
      .align(Alignment.TopStart)
      .backgroundColor('#FAF9F5')
    }
    .width('100%')
    .height('100%')
    .backgroundColor('#FAF9F5')
  }

  // ==================== TAB 4: 设置 ====================
  @Builder
  private buildSettingsTab() {
    Column() {
      Blank().height(this.topAvoidVp).width('100%').backgroundColor('#FAF9F5')
      Scroll() {
        Column({ space: 14 }) {
          this.buildPageHeader('设置')

        Column({ space: 16 }) {
          Row() {
            Column({ space: 3 }) {
              Text('局域网转发总开关')
                .fontSize(15)
                .fontWeight(FontWeight.Medium)
                .fontColor('#141413')
              Text('关闭后暂停向 Windows 发送验证码与中转站内容')
                .fontSize(12)
                .fontColor('#6B655D')
            }
            .layoutWeight(1)
            .alignItems(HorizontalAlign.Start)

            Toggle({ type: ToggleType.Switch, isOn: this.relayEnabled })
              .selectedColor('#D97757')
              .onChange(async (isOn: boolean) => {
                this.relayEnabled = isOn;
                await this.savePrefs();
                this.statusText = isOn ? '已开启局域网转发' : '已关闭转发（所有信息保留在手机）';
              })
          }
          .width('100%')

          Divider().color('#EAE5DC')

          Row() {
            Column({ space: 3 }) {
              Text('仅限家庭局域网通信')
                .fontSize(15)
                .fontWeight(FontWeight.Medium)
                .fontColor('#141413')
              Text('所有验证码与中转站数据仅在局域网内直传，不经过外部云端')
                .fontSize(12)
                .fontColor('#6B655D')
            }
            .layoutWeight(1)
            .alignItems(HorizontalAlign.Start)

            Text('已保护')
              .fontSize(12)
              .fontColor('#3F8E62')
              .fontWeight(FontWeight.Medium)
          }
          .width('100%')
        }
        .width('100%')
        .padding(16)
        .backgroundColor('#FFFFFF')
        .border({ width: 1, color: '#E2DDD2' })
        .borderRadius(14)

        Column({ space: 8 }) {
          Text('关于 HarmonyRelay')
            .fontSize(15)
            .fontWeight(FontWeight.Bold)
            .fontColor('#141413')
          Text('版本：v1.0.0（HarmonyOS NEXT 原生版）')
            .fontSize(12.5)
            .fontColor('#6B655D')
          Text(`当前配对电脑：http://${this.host}:${this.portText}`)
            .fontSize(12.5)
            .fontColor('#6B655D')
        }
        .width('100%')
        .padding(16)
        .alignItems(HorizontalAlign.Start)
        .backgroundColor('#FFFFFF')
        .border({ width: 1, color: '#E2DDD2' })
        .borderRadius(14)
      }
        .padding({ top: 10, left: 16, right: 16, bottom: 20 })
      }
      .width('100%')
      .layoutWeight(1)
      .align(Alignment.TopStart)
      .backgroundColor('#FAF9F5')
    }
    .width('100%')
    .height('100%')
    .backgroundColor('#FAF9F5')
  }

  // ==================== BOTTOM TAB ITEM ====================
  @Builder
  private buildTabItem(index: number, title: string, symbol: Resource) {
    Column({ space: 3 }) {
      SymbolGlyph(symbol)
        .fontSize(22)
        .fontColor([this.currentTab === index ? '#D97757' : '#8C857B'])
      Text(title)
        .fontSize(11)
        .fontWeight(this.currentTab === index ? FontWeight.Bold : FontWeight.Normal)
        .fontColor(this.currentTab === index ? '#D97757' : '#8C857B')
    }
    .width('100%')
    .height('100%')
    .padding({ top: 6, bottom: Math.max(8, this.bottomAvoidVp - 13) })
    .justifyContent(FlexAlign.Center)
    .backgroundColor('#F3F1EA')
  }

  build() {
    Stack() {
      Tabs({ barPosition: BarPosition.End, index: this.currentTab, controller: this.tabsController }) {
        TabContent() {
          this.buildOtpTab()
        }
        .tabBar(this.buildTabItem(0, '验证码', $r('sys.symbol.key_shield')))

        TabContent() {
          this.buildHubTab()
        }
        .tabBar(this.buildTabItem(1, '中转站', $r('sys.symbol.square_grid_2x2')))

        TabContent() {
          this.buildPairTab()
        }
        .tabBar(this.buildTabItem(2, '配对', $r('sys.symbol.qrcode')))

        TabContent() {
          this.buildSettingsTab()
        }
        .tabBar(this.buildTabItem(3, '设置', $r('sys.symbol.gearshape')))
      }
      .barBackgroundColor('#F3F1EA')
      .barHeight(50 + Math.max(8, this.bottomAvoidVp - 13))
      .divider({ strokeWidth: 1, color: '#E8E4DA' })
      .onChange((idx: number) => {
        this.currentTab = idx;
      })
      .width('100%')
      .height('100%')
      .align(Alignment.TopStart)
      .backgroundColor('#FAF9F5')

      if (this.previewImageUrl.length > 0) {
        Column() {
          Image(this.previewImageUrl)
            .width('100%')
            .height('100%')
            .objectFit(ImageFit.Contain)
        }
        .width('100%')
        .height('100%')
        .backgroundColor('#E6141413')
        .padding({ top: this.topAvoidVp, bottom: this.bottomAvoidVp })
        .onClick(() => {
          this.previewImageUrl = '';
        })
      }
    }
    .width('100%')
    .height('100%')
  }
}
