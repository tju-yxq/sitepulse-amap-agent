/* eslint-disable @typescript-eslint/no-explicit-any */

declare global {
  interface Window {
    _AMapSecurityConfig?: {
      serviceHost?: string;
      securityJsCode?: string;
    };
    AMap?: any;
    Loca?: any;
  }
}

let amapPromise: Promise<{ AMap: any; Loca: any | null }> | null = null;
let loadedKey = '';

function injectScript(id: string, src: string, timeoutMs = 10000): Promise<void> {
  return new Promise((resolve, reject) => {
    const existing = document.getElementById(id);
    if (existing) {
      existing.remove();
    }
    const script = document.createElement('script');
    script.id = id;
    script.type = 'text/javascript';
    script.async = true;
    script.src = src;

    const timeout = window.setTimeout(() => {
      reject(new Error(`${id}_LOAD_TIMEOUT`));
    }, timeoutMs);

    script.onload = () => {
      window.clearTimeout(timeout);
      resolve();
    };
    script.onerror = () => {
      window.clearTimeout(timeout);
      reject(new Error(`${id}_SCRIPT_ERROR`));
    };
    document.head.appendChild(script);
  });
}

/**
 * Dynamically loads Amap JS API 2.0 AND Loca 2.0 using the Nginx security proxy
 * (`/_AMapService`) so `securityJsCode` is NEVER exposed in frontend code.
 * If Loca fails to load, still resolves with `{ AMap, Loca: null }` cleanly.
 */
export function loadAmapAndLoca(
  amapJsKey: string,
  securityProxy = '/_AMapService'
): Promise<{ AMap: any; Loca: any | null }> {
  if (!amapJsKey || !amapJsKey.trim()) {
    return Promise.reject(new Error('AMAP_JS_KEY_NOT_CONFIGURED'));
  }

  if (window.AMap && loadedKey === amapJsKey) {
    return Promise.resolve({ AMap: window.AMap, Loca: window.Loca || null });
  }

  if (amapPromise && loadedKey === amapJsKey) {
    return amapPromise;
  }

  loadedKey = amapJsKey;
  amapPromise = (async () => {
    const normalizedRel = securityProxy.startsWith('http')
      ? securityProxy
      : `./${securityProxy.replace(/^\/+/, '')}`;
    const proxyPath = securityProxy.startsWith('http')
      ? securityProxy.replace(/\/+$/, '')
      : new URL(normalizedRel, window.location.href).href.replace(/\/+$/, '');

    window._AMapSecurityConfig = {
      serviceHost: proxyPath,
    };

    await injectScript(
      'amap-js-sdk',
      `https://webapi.amap.com/maps?v=2.0&key=${encodeURIComponent(
        amapJsKey
      )}&plugin=AMap.Scale,AMap.ToolBar,AMap.ControlBar`
    );

    if (!window.AMap) {
      throw new Error('AMAP_GLOBAL_MISSING');
    }

    // Attempt to load Loca 2.0 for 3D PulseLinkLayer & extruded Hex PolygonLayer
    let loca: any = null;
    try {
      await injectScript(
        'amap-loca-sdk',
        `https://webapi.amap.com/loca?v=2.0.0&key=${encodeURIComponent(amapJsKey)}`,
        8000
      );
      if (window.Loca) {
        loca = window.Loca;
      }
    } catch {
      loca = null;
    }

    return { AMap: window.AMap, Loca: loca };
  })();

  return amapPromise;
}

/** Backward-compatible helper */
export async function loadAmapJsApi(
  amapJsKey: string,
  securityProxy = '/_AMapService'
): Promise<any> {
  const { AMap } = await loadAmapAndLoca(amapJsKey, securityProxy);
  return AMap;
}
