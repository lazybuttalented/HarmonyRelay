import { common } from '@kit.AbilityKit';
import { preferences } from '@kit.ArkData';
import { backgroundTaskManager } from '@kit.BackgroundTasksKit';
import { deviceInfo } from '@kit.BasicServicesKit';
import { hilog } from '@kit.PerformanceAnalysisKit';
import { HubRecord, HubSyncData, RelayClient, RelayConfig } from './RelayClient';
import {
  ensureCopyEventSubscriber,
  ensureNotificationPermission,
  makeBackgroundKeepAliveWantAgent,
  publishIncomingHubNotification,
  releaseCopyEventSubscriber
} from './SystemNotifier';

const PREF_NAME: string = 'harmony_relay_prefs';

class BackgroundRelayController {
  private ctx: common.UIAbilityContext | null = null;
  private client: RelayClient = new RelayClient();
  private pollTimerId: number = -1;
  private polling: boolean = false;
  private bgRunning: boolean = false;
  private cancelListenerRegistered: boolean = false;
  private hasSeededHubIds: boolean = false;
  private knownHubIds: Set<string> = new Set();

  private host: string = '';
  private port: number = 19876;
  private token: string = '';
  private e2eeKey: string = '';
  private deviceId: string = 'harmony_device';
  private relayEnabled: boolean = true;

  async init(ctx: common.UIAbilityContext): Promise<void> {
    this.ctx = ctx;
    await ensureCopyEventSubscriber();
    this.registerCancelListener();
    await this.reloadFromPrefs();
    this.startPolling();
  }

  private registerCancelListener(): void {
    if (this.cancelListenerRegistered) {
      return;
    }
    try {
      backgroundTaskManager.on('continuousTaskCancel', (info: backgroundTaskManager.ContinuousTaskCancelInfo) => {
        this.bgRunning = false;
        hilog.info(0x0000, 'HarmonyRelay', 'Continuous task cancelled (reason=%{public}d)', info.reason);
      });
      this.cancelListenerRegistered = true;
    } catch (_e) {
    }
  }

  async onEnterForeground(): Promise<void> {
    await this.reloadFromPrefs();
    // Release continuous background notification while user is actively viewing the app;
    // onBackground() will freshly start it again whenever user switches away.
    await this.stopBackgroundKeepAlive();
  }

  async reloadFromPrefs(): Promise<void> {
    if (!this.ctx) {
      return;
    }
    try {
      const pref = await preferences.getPreferences(this.ctx, PREF_NAME);
      this.host = ((await pref.get('host', '')) as string).trim();
      const portStr = ((await pref.get('portText', '19876')) as string).trim();
      this.port = Number(portStr) || 19876;
      this.token = ((await pref.get('token', '')) as string).trim();
      this.e2eeKey = ((await pref.get('e2eeKey', '')) as string).trim();
      this.relayEnabled = (await pref.get('relayEnabled', true)) as boolean;
      let devId = ((await pref.get('deviceId', '')) as string).trim();
      if (!devId) {
        devId = `hm_${Date.now().toString(36)}_${Math.floor(Math.random() * 1000000).toString(36)}`;
        await pref.put('deviceId', devId);
        await pref.flush();
      }
      this.deviceId = devId;
      if (!this.relayEnabled && this.bgRunning) {
        await this.stopBackgroundKeepAlive();
      }
    } catch (_e) {
    }
  }

  private buildConfig(): RelayConfig {
    const devName = deviceInfo.marketName || deviceInfo.productModel || 'HarmonyOS 手机';
    return {
      host: this.host,
      port: this.port,
      token: this.token,
      e2eeKey: this.e2eeKey,
      deviceId: this.deviceId,
      deviceName: devName,
      enabled: this.relayEnabled
    };
  }

  async startBackgroundKeepAlive(): Promise<void> {
    if (!this.ctx || !this.relayEnabled || !this.host || !this.token) {
      return;
    }
    if (this.bgRunning) {
      return;
    }
    try {
      await ensureNotificationPermission(this.ctx);
      const agent = await makeBackgroundKeepAliveWantAgent();
      await backgroundTaskManager.startBackgroundRunning(
        this.ctx,
        backgroundTaskManager.BackgroundMode.DATA_TRANSFER,
        agent
      );
      this.bgRunning = true;
      hilog.info(0x0000, 'HarmonyRelay', 'Background DATA_TRANSFER continuous task started');
    } catch (e) {
      hilog.warn(0x0000, 'HarmonyRelay', 'startBackgroundRunning skipped/failed: %{public}s', JSON.stringify(e));
    }
  }

  async stopBackgroundKeepAlive(): Promise<void> {
    if (!this.ctx || !this.bgRunning) {
      return;
    }
    try {
      await backgroundTaskManager.stopBackgroundRunning(this.ctx);
    } catch (_e) {
    } finally {
      this.bgRunning = false;
    }
  }

  startPolling(): void {
    if (this.pollTimerId !== -1) {
      return;
    }
    this.pollTimerId = setInterval(() => {
      this.pollOnce();
    }, 2500);
  }

  async pollOnce(): Promise<HubSyncData | null> {
    if (this.polling || !this.ctx || !this.relayEnabled || !this.host || !this.token) {
      return null;
    }
    this.polling = true;
    try {
      const cfg = this.buildConfig();
      const data = await this.client.fetchSyncData(cfg);
      if (data.errorMessage) {
        AppStorage.setOrCreate('bgSyncError', data.errorMessage);
        return data;
      }

      AppStorage.setOrCreate('bgSyncError', '');
      if (!this.hasSeededHubIds) {
        for (const item of data.items) {
          this.knownHubIds.add(item.id);
        }
        this.hasSeededHubIds = true;
      } else {
        const freshIncoming: HubRecord[] = [];
        for (const item of data.items) {
          if (!this.knownHubIds.has(item.id)) {
            this.knownHubIds.add(item.id);
            if (item.direction === 'pc_to_phone') {
              freshIncoming.push(item);
            }
          }
        }
        // Publish real system status-bar notifications for each newly arrived PC item
        for (const incoming of freshIncoming) {
          await publishIncomingHubNotification(this.ctx, this.client, cfg, incoming);
        }
      }

      AppStorage.setOrCreate('bgSyncVersion', Date.now());
      return data;
    } catch (_e) {
      return null;
    } finally {
      this.polling = false;
    }
  }

  markKnownId(itemId: string): void {
    if (itemId) {
      this.knownHubIds.add(itemId);
    }
  }

  async destroy(): Promise<void> {
    if (this.pollTimerId !== -1) {
      clearInterval(this.pollTimerId);
      this.pollTimerId = -1;
    }
    if (this.cancelListenerRegistered) {
      try {
        backgroundTaskManager.off('continuousTaskCancel');
      } catch (_e) {
      }
      this.cancelListenerRegistered = false;
    }
    await this.stopBackgroundKeepAlive();
    releaseCopyEventSubscriber();
  }
}

export const backgroundRelay = new BackgroundRelayController();
