import { notificationManager } from '@kit.NotificationKit';
import { common, wantAgent, wantConstant } from '@kit.AbilityKit';
import { commonEventManager, pasteboard } from '@kit.BasicServicesKit';
import { fileIo, fileUri } from '@kit.CoreFileKit';
import { hilog } from '@kit.PerformanceAnalysisKit';
import { HubRecord, RelayClient, RelayConfig } from './RelayClient';

const BUNDLE_NAME: string = 'com.harmonyrelay.app';
const ABILITY_NAME: string = 'EntryAbility';
export const ACTION_COPY_EVENT: string = 'com.harmonyrelay.app.ACTION_COPY';

let nextNotifId: number = 1001;
let slotReady: boolean = false;
let copySubscriber: commonEventManager.CommonEventSubscriber | null = null;

export function guessMimeTypeForFile(fileName: string): string {
  const dot = fileName.lastIndexOf('.');
  const ext = dot >= 0 ? fileName.substring(dot + 1).toLowerCase() : '';
  const map: Record<string, string> = {
    'png': 'image/png',
    'jpg': 'image/jpeg',
    'jpeg': 'image/jpeg',
    'webp': 'image/webp',
    'gif': 'image/gif',
    'bmp': 'image/bmp',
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

export async function ensureNotificationPermission(ctx: common.UIAbilityContext): Promise<boolean> {
  try {
    const enabled = await notificationManager.isNotificationEnabled();
    if (!enabled) {
      await notificationManager.requestEnableNotification(ctx);
    }
    const finalEnabled = await notificationManager.isNotificationEnabled();
    if (finalEnabled && !slotReady) {
      try {
        await notificationManager.addSlot(notificationManager.SlotType.SOCIAL_COMMUNICATION);
      } catch (_slotErr) {
      }
      slotReady = true;
    }
    return finalEnabled;
  } catch (_e) {
    return false;
  }
}

/**
 * Subscribe to the background common event fired when the user taps "复制" on a system notification.
 * Copies text directly to the system clipboard WITHOUT bringing HarmonyRelay to the foreground.
 */
export async function ensureCopyEventSubscriber(): Promise<void> {
  if (copySubscriber !== null) {
    return;
  }
  try {
    const info: commonEventManager.CommonEventSubscribeInfo = {
      events: [ACTION_COPY_EVENT]
    };
    copySubscriber = await commonEventManager.createSubscriber(info);
    commonEventManager.subscribe(copySubscriber, async (err, data) => {
      if (err || !data || !data.parameters) {
        return;
      }
      const params = data.parameters as Record<string, Object>;
      const textVal = params['hrText'];
      const notifIdVal = params['hrNotifId'];
      if (typeof textVal === 'string' && textVal.length > 0) {
        try {
          const pbData = pasteboard.createData(pasteboard.MIMETYPE_TEXT_PLAIN, textVal);
          await pasteboard.getSystemPasteboard().setData(pbData);
          hilog.info(0x0000, 'HarmonyRelay', 'Background notification copy succeeded');
        } catch (pbErr) {
          hilog.error(0x0000, 'HarmonyRelay', 'Background pasteboard write failed: %{public}s', JSON.stringify(pbErr));
        }
      }
      if (typeof notifIdVal === 'number' && notifIdVal > 0) {
        try {
          await notificationManager.cancel(notifIdVal);
        } catch (_cancelErr) {
        }
      }
    });
  } catch (e) {
    hilog.error(0x0000, 'HarmonyRelay', 'Failed to subscribe copy common event: %{public}s', JSON.stringify(e));
  }
}

export function releaseCopyEventSubscriber(): void {
  if (copySubscriber !== null) {
    try {
      commonEventManager.unsubscribe(copySubscriber);
    } catch (_e) {
    }
    copySubscriber = null;
  }
}

async function makeSilentCopyWantAgent(requestCode: number, notifId: number, text: string): Promise<object> {
  const params: Record<string, Object> = {
    'hrText': text,
    'hrNotifId': notifId
  };
  const info: wantAgent.WantAgentInfo = {
    wants: [
      {
        action: ACTION_COPY_EVENT,
        parameters: params
      }
    ],
    actionType: wantAgent.OperationType.SEND_COMMON_EVENT,
    requestCode: requestCode,
    actionFlags: [wantAgent.WantAgentFlags.UPDATE_PRESENT_FLAG]
  };
  return await wantAgent.getWantAgent(info);
}

async function makeDirectExternalViewWantAgent(
  requestCode: number,
  localPath: string,
  fileName: string
): Promise<object> {
  const uri = fileUri.getUriFromPath(localPath);
  const mime = guessMimeTypeForFile(fileName);
  const info: wantAgent.WantAgentInfo = {
    wants: [
      {
        action: 'ohos.want.action.viewData',
        uri: uri,
        type: mime,
        flags: wantConstant.Flags.FLAG_AUTH_READ_URI_PERMISSION | wantConstant.Flags.FLAG_AUTH_WRITE_URI_PERMISSION
      }
    ],
    actionType: wantAgent.OperationType.START_ABILITY,
    requestCode: requestCode,
    actionFlags: [wantAgent.WantAgentFlags.UPDATE_PRESENT_FLAG]
  };
  return await wantAgent.getWantAgent(info);
}

async function makeFallbackAppWantAgent(requestCode: number, action: string, item: HubRecord): Promise<object> {
  const params: Record<string, Object> = {
    'hrAction': action,
    'hrItemId': item.id,
    'hrText': item.text || ''
  };
  const info: wantAgent.WantAgentInfo = {
    wants: [
      {
        bundleName: BUNDLE_NAME,
        abilityName: ABILITY_NAME,
        parameters: params
      }
    ],
    actionType: wantAgent.OperationType.START_ABILITY,
    requestCode: requestCode,
    actionFlags: [wantAgent.WantAgentFlags.UPDATE_PRESENT_FLAG]
  };
  return await wantAgent.getWantAgent(info);
}

export async function makeBackgroundKeepAliveWantAgent(): Promise<object> {
  const info: wantAgent.WantAgentInfo = {
    wants: [
      {
        bundleName: BUNDLE_NAME,
        abilityName: ABILITY_NAME
      }
    ],
    actionType: wantAgent.OperationType.START_ABILITY,
    requestCode: 9001,
    actionFlags: [wantAgent.WantAgentFlags.UPDATE_PRESENT_FLAG]
  };
  return await wantAgent.getWantAgent(info);
}

/**
 * Publish a real HarmonyOS system status-bar / banner notification for an incoming PC item:
 * - Text -> "复制" button uses SEND_COMMON_EVENT to copy silently WITHOUT opening HarmonyRelay UI
 * - Image / Video / File -> pre-downloads decrypted file to cacheDir, then "打开" button uses
 *   direct ohos.want.action.viewData WantAgent to preview image or open in external app directly
 *   WITHOUT bringing HarmonyRelay to the foreground.
 */
export async function publishIncomingHubNotification(
  ctx: common.UIAbilityContext,
  client: RelayClient,
  cfg: RelayConfig,
  item: HubRecord
): Promise<boolean> {
  try {
    const ok = await ensureNotificationPermission(ctx);
    if (!ok) {
      return false;
    }
    await ensureCopyEventSubscriber();

    const notifId = nextNotifId++;
    const isText = item.kind === 'text';
    const isImage = item.kind === 'image';

    const title = isText
      ? '电脑发来新文本'
      : (isImage ? '电脑发来新图片' : '电脑发来新文件');
    const bodyText = isText
      ? (item.text.length > 90 ? `${item.text.substring(0, 90)}...` : item.text)
      : (item.file_name || item.title || '收到新文件');

    let tapAgent: object;
    let btnTitle: string;
    let btnAgent: object;

    if (isText) {
      btnTitle = '复制';
      btnAgent = await makeSilentCopyWantAgent(notifId * 10 + 2, notifId, item.text);
      // Tapping either the button OR the notification body copies silently without jumping to app!
      tapAgent = btnAgent;
    } else {
      btnTitle = '打开';
      const safeName = (item.file_name || 'file.bin').replace(/[\\/:*?"<>|]/g, '_');
      const localPath = `${ctx.cacheDir}/${item.id}_${safeName}`;
      let ready = false;
      try {
        if (fileIo.accessSync(localPath) && fileIo.statSync(localPath).size > 0) {
          ready = true;
        }
      } catch (_e) {
      }
      if (!ready) {
        ready = await client.downloadFileToPath(cfg, item.id, localPath);
      }

      if (ready) {
        btnAgent = await makeDirectExternalViewWantAgent(notifId * 10 + 2, localPath, item.file_name || safeName);
        tapAgent = btnAgent;
      } else {
        btnAgent = await makeFallbackAppWantAgent(notifId * 10 + 2, 'open', item);
        tapAgent = await makeFallbackAppWantAgent(notifId * 10 + 1, 'view', item);
      }
    }

    const request: notificationManager.NotificationRequest = {
      id: notifId,
      notificationSlotType: notificationManager.SlotType.SOCIAL_COMMUNICATION,
      isFloatingIcon: true,
      tapDismissed: true,
      content: {
        notificationContentType: notificationManager.ContentType.NOTIFICATION_CONTENT_BASIC_TEXT,
        normal: {
          title: title,
          text: bodyText,
          additionalText: 'HarmonyRelay'
        }
      },
      wantAgent: tapAgent,
      actionButtons: [
        {
          title: btnTitle,
          wantAgent: btnAgent
        }
      ]
    };

    await notificationManager.publish(request);
    return true;
  } catch (e) {
    hilog.error(0x0000, 'HarmonyRelay', 'Publish notification failed: %{public}s', JSON.stringify(e));
    return false;
  }
}
