import { socket } from '@kit.NetworkKit';
import { util } from '@kit.ArkTS';
import { computeTokenFingerprint } from './RelayCrypto';

export const DISCOVERY_PORT: number = 19877;

export interface DiscoveredPc {
  deviceId: string;
  deviceName: string;
  ip: string;
  port: number;
  tokenFp: string;
  cryptoV: number;
}

interface RawAnnounce {
  type?: string;
  service?: string;
  device_id?: string;
  device_name?: string;
  ip?: string;
  port?: number;
  token_fp?: string;
  crypto_v?: number;
}

const textDecoder = util.TextDecoder.create('utf-8');

/**
 * Broadcasts a lightweight UDP probe on port 19877 to discover HarmonyRelay Windows servers
 * on the same home Wi-Fi LAN. Matches one-way token fingerprint when token is provided.
 */
export async function discoverLanPcs(
  token: string = '',
  hintHost: string = '',
  timeoutMs: number = 1800
): Promise<DiscoveredPc[]> {
  const tokenFp = await computeTokenFingerprint(token);
  const udp = socket.constructUDPSocketInstance();
  const foundMap: Map<string, DiscoveredPc> = new Map();

  try {
    await udp.bind({ address: '0.0.0.0', port: 0, family: 1 });
    await udp.setExtraOptions({ broadcast: true });

    const probePayload = JSON.stringify({
      type: 'harmonyrelay_discover',
      v: 1,
      token_fp: tokenFp
    });

    const targets: string[] = ['255.255.255.255'];
    const hostParts = hintHost.trim().split('.');
    if (hostParts.length === 4) {
      const subnetBroadcast = `${hostParts[0]}.${hostParts[1]}.${hostParts[2]}.255`;
      if (!targets.includes(subnetBroadcast)) {
        targets.push(subnetBroadcast);
      }
    }

    return await new Promise<DiscoveredPc[]>((resolve) => {
      let finished = false;
      const done = () => {
        if (finished) {
          return;
        }
        finished = true;
        resolve(Array.from(foundMap.values()));
      };

      const timer = setTimeout(() => {
        done();
      }, timeoutMs);

      udp.on('message', (msgInfo: socket.SocketMessageInfo) => {
        try {
          const text = textDecoder.decodeToString(new Uint8Array(msgInfo.message));
          const parsed = JSON.parse(text) as RawAnnounce;
          if (parsed.type !== 'harmonyrelay_announce' || parsed.service !== 'HarmonyRelay') {
            return;
          }
          const ip = (parsed.ip || msgInfo.remoteInfo?.address || '').trim();
          const port = Number(parsed.port) || 19876;
          if (!ip) {
            return;
          }
          const item: DiscoveredPc = {
            deviceId: parsed.device_id || '',
            deviceName: parsed.device_name || 'Windows PC',
            ip: ip,
            port: port,
            tokenFp: parsed.token_fp || '',
            cryptoV: Number(parsed.crypto_v) || 1
          };
          foundMap.set(`${ip}:${port}`, item);

          // If looking for our paired PC and fingerprint matched, resolve promptly!
          if (tokenFp && item.tokenFp === tokenFp) {
            clearTimeout(timer);
            done();
          }
        } catch (_e) {
        }
      });

      for (const addr of targets) {
        udp.send({
          data: probePayload,
          address: { address: addr, port: DISCOVERY_PORT, family: 1 }
        }).catch(() => {
        });
      }
    });
  } catch (_e) {
    return Array.from(foundMap.values());
  } finally {
    try {
      udp.off('message');
      await udp.close();
    } catch (_err) {
    }
  }
}
