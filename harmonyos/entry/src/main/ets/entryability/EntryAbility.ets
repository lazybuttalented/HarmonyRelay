import { UIAbility, Want, AbilityConstant } from '@kit.AbilityKit';
import { window } from '@kit.ArkUI';
import { hilog } from '@kit.PerformanceAnalysisKit';

export default class EntryAbility extends UIAbility {
  private handleIncomingWant(want: Want): void {
    if (want.parameters) {
      const sharedText = want.parameters['ability.params.stream'] || want.parameters['text'] || '';
      if (typeof sharedText === 'string' && sharedText.trim().length > 0) {
        AppStorage.setOrCreate('pendingSharedText', sharedText.trim());
      }
    }
    if (want.uri && want.uri.length > 0) {
      AppStorage.setOrCreate('pendingSharedUri', want.uri);
    }
  }

  onCreate(want: Want, _launchParam: AbilityConstant.LaunchParam): void {
    hilog.info(0x0000, 'HarmonyRelay', 'EntryAbility onCreate');
    this.handleIncomingWant(want);
  }

  onNewWant(want: Want, _launchParam: AbilityConstant.LaunchParam): void {
    hilog.info(0x0000, 'HarmonyRelay', 'EntryAbility onNewWant');
    this.handleIncomingWant(want);
  }

  onWindowStageCreate(windowStage: window.WindowStage): void {
    windowStage.loadContent('pages/Index', (err) => {
      if (err.code) {
        hilog.error(0x0000, 'HarmonyRelay', 'Failed to load content: %{public}s', JSON.stringify(err));
        return;
      }
      try {
        const mainWin = windowStage.getMainWindowSync();
        mainWin.setWindowLayoutFullScreen(true);
        mainWin.setWindowBackgroundColor('#FAF9F5');
        mainWin.setWindowSystemBarProperties({
          statusBarColor: '#00000000',
          statusBarContentColor: '#141413',
          navigationBarColor: '#00000000',
          navigationBarContentColor: '#141413'
        });

        const uiCtx = mainWin.getUIContext();
        const updateAvoidAreas = () => {
          const sysArea = mainWin.getWindowAvoidArea(window.AvoidAreaType.TYPE_SYSTEM);
          const indArea = mainWin.getWindowAvoidArea(window.AvoidAreaType.TYPE_NAVIGATION_INDICATOR);
          AppStorage.setOrCreate('topAvoidVp', uiCtx.px2vp(sysArea.topRect.height));
          AppStorage.setOrCreate('bottomAvoidVp', uiCtx.px2vp(indArea.bottomRect.height));
        };
        updateAvoidAreas();
        mainWin.on('avoidAreaChange', () => {
          updateAvoidAreas();
        });
      } catch (e) {
        hilog.error(0x0000, 'HarmonyRelay', 'Failed to configure immersive window: %{public}s', JSON.stringify(e));
      }
    });
  }
}
