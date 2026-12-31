import { ILockdownProvider } from './types';
import { MacLockdownProvider } from './macos/macLockdown';
import { WindowsLockdownProvider } from './windows/winLockdown';
import { FallbackLockdownProvider } from './linux/fallbackLockdown';

let cachedProvider: ILockdownProvider | null = null;

export function getPlatformLockdownProvider(): ILockdownProvider {
  if (cachedProvider) return cachedProvider;

  if (process.platform === 'darwin') {
    cachedProvider = new MacLockdownProvider();
  } else if (process.platform === 'win32') {
    cachedProvider = new WindowsLockdownProvider();
  } else {
    cachedProvider = new FallbackLockdownProvider();
  }

  return cachedProvider;
}

export * from './types';
