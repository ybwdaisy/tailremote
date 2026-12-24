export const I18N_VERSION = '7b5fcc04e517';

export const SUPPORTED_LOCALES = [
  'en',
  'zh-Hans',
  'zh-Hant',
  'ja',
  'ko',
  'de',
  'fr',
  'es',
  'pt',
];

const SUPPORTED_SET = new Set(SUPPORTED_LOCALES);
const DEFAULT_CDN_BASE = 'https://dl.tailremote.com/i18n';
const DEFAULT_FETCH_TIMEOUT_MS = 4000;
const STORAGE_PREFIX = 'tailremote.i18n.';

// The upstream CDN and cached packs do not contain this fork's controls.
const LOCK_LABELS = {
  "de": {
    "keys.mission": "Mission Control",
    "keys.windows": "App-Fenster",
    "keys.previous": "Voriger Space",
    "keys.next": "Nächster Space",
    "keys.switch": "App wechseln",
    "keys.desktop": "Schreibtisch zeigen",
    "keys.lock": "Bildschirm sperren",
    "keys.confirm": "Auswählen",
    "conn.localTakeover": "Lokale Steuerung übernommen. Die Remote-Sitzung wurde beendet.",
    "hud.coding": "Code",
    "hud.buffer": "Puffer {ms} ms",
    "hud.decode": "Dekodierung {ms} ms",
    "panel.autoMatch": "Beim Verbinden anpassen",
    "panel.coding": "Code mit niedriger Latenz",
    "panel.codingDesc": "Weniger Videopuffer für schnellere Rückmeldung beim Tippen. Bei Netzschwankungen kann das Bild ruckeln.",
    "panel.codingUnsupported": "Dieser Browser konnte den Videopuffer nicht anpassen."
  },
  "es": {
    "keys.mission": "Mission Control",
    "keys.windows": "Ventanas de app",
    "keys.previous": "Escritorio anterior",
    "keys.next": "Escritorio siguiente",
    "keys.switch": "Cambiar de app",
    "keys.desktop": "Mostrar escritorio",
    "keys.lock": "Bloquear pantalla",
    "keys.confirm": "Elegir",
    "conn.localTakeover": "Se retomó el control local. La sesión remota ha finalizado.",
    "hud.coding": "Código",
    "hud.buffer": "Búfer {ms} ms",
    "hud.decode": "Decodificación {ms} ms",
    "panel.autoMatch": "Ajustar al conectar",
    "panel.coding": "Código de baja latencia",
    "panel.codingDesc": "Reduce el búfer de vídeo para agilizar la respuesta al escribir. Si la red es inestable, puede haber saltos.",
    "panel.codingUnsupported": "El navegador no pudo ajustar el búfer de vídeo."
  },
  "fr": {
    "keys.mission": "Mission Control",
    "keys.windows": "Fenêtres de l’app",
    "keys.previous": "Bureau précédent",
    "keys.next": "Bureau suivant",
    "keys.switch": "Changer d’app",
    "keys.desktop": "Afficher le bureau",
    "keys.lock": "Verrouiller l’écran",
    "keys.confirm": "Choisir",
    "conn.localTakeover": "Le contrôle local a repris. La session distante est terminée.",
    "hud.coding": "Code",
    "hud.buffer": "Tampon {ms} ms",
    "hud.decode": "Décodage {ms} ms",
    "panel.autoMatch": "Adapter à la connexion",
    "panel.coding": "Code à faible latence",
    "panel.codingDesc": "Réduit la mise en mémoire tampon pour accélérer la réponse à la frappe. Une connexion instable peut provoquer des saccades.",
    "panel.codingUnsupported": "Ce navigateur n’a pas pu régler le tampon vidéo."
  },
  "ja": {
    "keys.mission": "Mission Control",
    "keys.windows": "アプリのウインドウ",
    "keys.previous": "前のデスクトップ",
    "keys.next": "次のデスクトップ",
    "keys.switch": "アプリを切り替える",
    "keys.desktop": "デスクトップを表示",
    "keys.lock": "画面をロック",
    "keys.confirm": "決定",
    "conn.localTakeover": "Mac のローカル操作が再開されたため、リモート接続を終了しました。",
    "hud.coding": "コード",
    "hud.buffer": "バッファ {ms} ms",
    "hud.decode": "デコード {ms} ms",
    "panel.autoMatch": "接続時に自動調整",
    "panel.coding": "低遅延コーディング",
    "panel.codingDesc": "映像のバッファを減らして入力の反映を早めます。回線が不安定だと映像が途切れることがあります。",
    "panel.codingUnsupported": "このブラウザーでは映像バッファの設定を適用できませんでした。"
  },
  "ko": {
    "keys.mission": "Mission Control",
    "keys.windows": "앱 윈도우",
    "keys.previous": "이전 데스크탑",
    "keys.next": "다음 데스크탑",
    "keys.switch": "앱 전환",
    "keys.desktop": "데스크탑 보기",
    "keys.lock": "화면 잠금",
    "keys.confirm": "선택",
    "conn.localTakeover": "로컬 제어가 재개되어 원격 연결이 종료되었습니다.",
    "hud.coding": "코딩",
    "hud.buffer": "버퍼 {ms} ms",
    "hud.decode": "디코딩 {ms} ms",
    "panel.autoMatch": "연결 시 자동 맞춤",
    "panel.coding": "저지연 코딩",
    "panel.codingDesc": "영상 버퍼를 줄여 입력 반응을 높입니다. 네트워크가 불안정하면 화면이 끊길 수 있습니다.",
    "panel.codingUnsupported": "이 브라우저에서 영상 버퍼 설정을 적용하지 못했습니다."
  },
  "pt": {
    "keys.mission": "Mission Control",
    "keys.windows": "Janelas do app",
    "keys.previous": "Mesa anterior",
    "keys.next": "Próxima mesa",
    "keys.switch": "Trocar de app",
    "keys.desktop": "Mostrar mesa",
    "keys.lock": "Bloquear tela",
    "keys.confirm": "Escolher",
    "conn.localTakeover": "O controle local foi retomado. A sessão remota foi encerrada.",
    "hud.coding": "Código",
    "hud.buffer": "Buffer {ms} ms",
    "hud.decode": "Decodificação {ms} ms",
    "panel.autoMatch": "Ajustar ao conectar",
    "panel.coding": "Código com baixa latência",
    "panel.codingDesc": "Reduz o buffer de vídeo para agilizar a resposta à digitação. Uma rede instável pode causar travamentos.",
    "panel.codingUnsupported": "O navegador não conseguiu ajustar o buffer de vídeo."
  },
  "zh-Hans": {
    "keys.mission": "调度中心",
    "keys.windows": "应用窗口",
    "keys.previous": "上个桌面",
    "keys.next": "下个桌面",
    "keys.switch": "切换应用",
    "keys.desktop": "显示桌面",
    "keys.lock": "锁定屏幕",
    "keys.confirm": "确定",
    "conn.localTakeover": "Mac 已由本地接管，远程连接已断开。",
    "hud.coding": "编程",
    "hud.buffer": "缓冲 {ms} ms",
    "hud.decode": "解码 {ms} ms",
    "panel.autoMatch": "连接时自动匹配",
    "panel.coding": "低延迟编程",
    "panel.codingDesc": "减少视频缓冲，让打字反馈更快。网络波动时画面可能卡顿。",
    "panel.codingUnsupported": "当前浏览器未能应用低延迟缓冲设置。"
  },
  "zh-Hant": {
    "keys.mission": "指揮中心",
    "keys.windows": "應用程式視窗",
    "keys.previous": "上一個桌面",
    "keys.next": "下一個桌面",
    "keys.switch": "切換應用程式",
    "keys.desktop": "顯示桌面",
    "keys.lock": "鎖定螢幕",
    "keys.confirm": "確定",
    "conn.localTakeover": "Mac 已由本機接管，遠端連線已中斷。",
    "hud.coding": "編程",
    "hud.buffer": "緩衝 {ms} ms",
    "hud.decode": "解碼 {ms} ms",
    "panel.autoMatch": "連線時自動匹配",
    "panel.coding": "低延遲編程",
    "panel.codingDesc": "減少視訊緩衝，讓打字回應更快。網路不穩時畫面可能卡頓。",
    "panel.codingUnsupported": "目前的瀏覽器無法套用低延遲緩衝設定。"
  }
};

const EN_DICT = {
  "keys.mission": "Mission Control",
  "keys.windows": "App windows",
  "keys.previous": "Previous desktop",
  "keys.next": "Next desktop",
  "keys.switch": "Switch apps",
  "keys.desktop": "Show desktop",
  "keys.lock": "Lock screen",
  "keys.confirm": "Select",
  "stage.aria": "Remote desktop",
  "hud.connecting": "Connecting…",
  "hud.waiting": "Waiting…",
  "hud.coding": "Coding",
  "hud.buffer": "Buffer {ms} ms",
  "hud.decode": "Decode {ms} ms",
  "hud.loss": "{pct}% loss",
  "net.slowHint": "Slow connection",
  "net.slowHintCheckRelay": "Slow connection · Check relay in Stream",
  "net.switchedH264": "Switched to H.264 for smoother playback.",
  "toast.dismiss": "Dismiss",
  "drop.downloads.title": "Downloads",
  "drop.desktop.title": "Desktop",
  "drop.clipboard.title": "Clipboard",
  "drop.default": "Default",
  "drop.copyToDesktop": "Copy to Desktop",
  "drop.copyToFolder": "Copy to {name}",
  "drop.copyToDownloads": "Copy to Downloads",
  "drop.pasteInto": "Drop to paste into {name}",
  "mouse.controls": "Mouse controls",
  "mouse.left.aria": "Left click or hold to drag",
  "mouse.mid.aria": "Middle click or hold to drag",
  "mouse.right.aria": "Right click or hold to drag",
  "keys.special": "Special keys",
  "keys.hide": "Hide keyboard",
  "conn.connecting": "Connecting to your desktop…",
  "conn.connectingTo": "Connecting to {name}…",
  "conn.authPrompt": "Enter access token to connect",
  "conn.authPlaceholder": "Access token",
  "conn.connect": "Connect",
  "conn.badToken": "Incorrect passcode.",
  "conn.switchDirection": "Disconnect and switch",
  "conn.cancel": "Cancel",
  "conn.reconnect": "Reconnect",
  "conn.failed": "Couldn’t connect to the remote desktop.",
  "ai.copy": "Copy for AI",
  "ai.copied": "Copied · Paste to AI",
  "conn.enableDataSaver": "Enable Data Saver",
  "conn.tryH264": "Switch to H.264",
  "conn.diagIce": "Connecting to host…",
  "conn.diagNoVideo": "Connected · waiting for video…",
  "conn.diagDecode": "Connected · starting video…",
  "conn.addVirtual": "Add virtual display",
  "conn.sameDevice": "This is your own desktop. Choose another desktop from the TailRemote menu.",
  "conn.displayGone": "This display is no longer connected.",
  "conn.needScreenPerm": "Enable Screen Recording on the host to view its desktop.",
  "conn.noDisplay": "No display connected on this device.",
  "conn.activeOtherTab": "This display is active in another tab.",
  "conn.noWebRTC": "This browser does not support WebRTC.",
  "conn.localTakeover": "Local control resumed. The remote session has ended.",
  "conn.directionSwitched": "Control switched to the other desktop.",
  "conn.lost": "Connection lost.",
  "conn.sessionLocked": "Windows is locked. Unlock it on the host or enable Remote Unlock.",
  "conn.reverseControl": "{name} is controlling this device. Switching will disconnect its remote desktop sessions with this device.",
  "conn.kept": "Existing connection kept.",
  "toolbar.aria": "Desktop controls",
  "toolbar.pin": "Pin toolbar",
  "toolbar.pinTitle": "Pin toolbar (keep visible)",
  "toolbar.unpinTitle": "Unpin toolbar (auto-hide)",
  "toolbar.display": "Display",
  "toolbar.displayTitle": "Display & resolution",
  "toolbar.stream": "Stream",
  "toolbar.streamTitle": "Stream & connection",
  "toolbar.sound": "Sound",
  "toolbar.mute": "Mute remote sound",
  "toolbar.unmute": "Unmute remote sound",
  "toolbar.mouse": "Mouse",
  "toolbar.mouseAria": "Toggle mouse buttons",
  "toolbar.keys": "Keys",
  "toolbar.fullscreen": "Full screen",
  "toolbar.exitFullscreen": "Exit full screen",
  "toolbar.fullscreenAria": "Toggle full screen",
  "toolbar.showControls": "Show controls",
  "toolbar.remoteInput": "Remote text input",
  "panel.displays": "Displays",
  "panel.scale": "Scale",
  "panel.fit": "Fit",
  "panel.actual": "1:1",
  "panel.openNewTab": "Open in new tab",
  "panel.openNamedNewTab": "Open {name} in new tab",
  "panel.removeVirtual": "Remove virtual display",
  "panel.addVirtualRow": "+ Add virtual display",
  "panel.addingVirtualDriver": "Setting up virtual display… approve any Windows driver prompt if shown",
  "panel.addVirtualTitle": "Create a virtual display matched 1:1 to this screen",
  "panel.streamMode": "Mode",
  "panel.auto": "Maxxing",
  "panel.dataSaver": "Data Saver",
  "panel.streamModeDesc": "Sharp image with best smoothness when possible. Data Saver uses less bandwidth.",
  "panel.autoMatch": "Match on connect",
  "panel.coding": "Low-latency coding",
  "panel.codingDesc": "Reduce video buffering for faster typing feedback. Unstable networks may stutter.",
  "panel.codingUnsupported": "This browser could not apply the video buffer setting.",
  "panel.statsHud": "Stats HUD",
  "panel.off": "Off",
  "panel.on": "On",
  "panel.sendCad": "Send Ctrl+Alt+Del",
  "sas.requiresUnlock": "Enable Remote Unlock in the Windows TailRemote app to send Ctrl+Alt+Del.",
  "panel.advanced": "Advanced & diagnostics",
  "panel.codec": "Codec",
  "panel.hdr": "HDR",
  "panel.swapCtrlCmd": "Swap Ctrl / Cmd",
  "panel.automatic": "Automatic",
  "panel.automaticCodec": "Automatic ({codec})",
  "panel.relayFixAction": "Copy AI fix prompt",
  "panel.relayFixCopied": "Copied",
  "wol.section": "Offline devices on this LAN",
  "wol.offline": "Offline",
  "wol.wake": "Wake",
  "time.justNow": "just now",
  "time.minAgo": "{n}m ago",
  "time.hourAgo": "{n}h ago",
  "time.dayAgo": "{n}d ago",
  "wol.sentVia": "Wake packet sent via {host}",
  "wol.failed": "Could not wake device",
  "panel.relayFixPrompt": "Read https://tailremote.com/SKILL.md and diagnose why TailRemote on {host} is relayed via {path}{detail}, then help me switch to a direct P2P connection.",
  "mode.retina": "Retina",
  "mode.retinaAria": "Retina scaling",
  "mode.retinaNote": "macOS uses 1× or 2× scaling.",
  "mode.match": "Match my screen",
  "mode.matchSize": "Match my screen ({size})",
  "mode.matchedSize": "Matched ({size})",
  "mode.matchVirtualTitle": "Apply this resolution to the virtual display",
  "mode.matchPhysicalTitle": "Change the resolution on the host Mac’s monitor",
  "mode.restore": "Restore",
  "mode.useVirtual": "Use a virtual display",
  "mode.hostResolution": "Host resolution",
  "transfer.uploadFailed": "Upload failed.",
  "transfer.networkError": "Network error during upload.",
  "transfer.copiedOn": "Copied on {name}",
  "transfer.copy": "Copy",
  "transfer.pasteTo": "Paste to {name}",
  "transfer.paste": "Paste",
  "transfer.downloadLabel": "Download \"{name}\" ({size})",
  "transfer.download": "Download",
  "transfer.fileCount": "{count} files",
  "transfer.queueAria": "File transfers",
  "transfer.queueTitle": "Transfers ({active} active)",
  "transfer.queueDone": "Transfers",
  "transfer.collapse": "Collapse",
  "transfer.expand": "Expand",
  "transfer.cancel": "Cancel",
  "transfer.cancelled": "Cancelled",
  "transfer.emptyFolder": "No files found in dropped folder.",
  "transfer.savedToDownloads": "Saved to Downloads",
  "transfer.savedToDesktop": "Saved to Desktop",
  "transfer.copiedToClipboard": "Copied to remote clipboard",
  "transfer.toastSavedDownloads": "Saved to Downloads · {summary}",
  "transfer.toastSavedDesktop": "Saved to Desktop · {summary}",
  "transfer.toastCopiedClipboard": "Copied to remote clipboard · {summary}",
  "transfer.savedToFolder": "Saved to {name}",
  "transfer.toastSavedFolder": "Saved to {name} · {summary}",
  "transfer.toastPastedInto": "Pasted into {name} · {summary}",
  "transfer.toastPasteManual": "Copied to remote clipboard — press {shortcut}",
  "transfer.etaSeconds": "{s}s left",
  "transfer.etaMinutes": "{m}m {s}s left",
  "transfer.folderProgress": "{name}/ ({done}/{total} files)",
  "transfer.multiProgress": "{count} items ({done}/{total} files)",
  "update.buttonAria": "Update host",
  "update.buttonTitle": "Update host to v{version}",
  "update.panelTitle": "New Version",
  "update.action": "Update Host",
  "update.downloading": "Downloading v{version}… {pct}%",
  "update.verifying": "Verifying update…",
  "update.installing": "Installing & restarting…",
  "update.reconnectingTitle": "Updating host to v{version}…",
  "update.reconnectingSub": "Reconnecting automatically once the host restarts.",
  "update.completedToast": "Host updated to v{version}",
  "update.failed": "Host update failed.",
};

const packs = Object.create(null);
const inFlight = new Map();
const listeners = new Set();
let localeOverride = null;
let currentLang = 'en';
let languageListenerBound = false;

function storageKey(lang) {
  return STORAGE_PREFIX + lang + '.' + I18N_VERSION;
}

function validatePack(obj) {
  if (!obj || typeof obj !== 'object' || Array.isArray(obj)) return null;
  const proto = Object.getPrototypeOf(obj);
  if (proto !== Object.prototype && proto !== null) return null;
  const out = Object.create(null);
  let count = 0;
  for (const [k, v] of Object.entries(obj)) {
    if (typeof v !== 'string') return null;
    if (!Object.prototype.hasOwnProperty.call(EN_DICT, k)) continue;
    out[k] = v;
    count++;
  }
  return count > 0 ? out : null;
}

function readCachedPack(lang) {
  try {
    if (typeof localStorage === 'undefined') return null;
    const key = storageKey(lang);
    const raw = localStorage.getItem(key);
    if (!raw) return null;
    const valid = validatePack(JSON.parse(raw));
    if (!valid) {
      localStorage.removeItem(key);
      return null;
    }
    return valid;
  } catch {
    return null;
  }
}

function writeCachedPack(lang, pack) {
  try {
    if (typeof localStorage === 'undefined') return;
    const prefix = STORAGE_PREFIX + lang + '.';
    const key = storageKey(lang);
    const stale = [];
    for (let i = 0; i < localStorage.length; i++) {
      const k = localStorage.key(i);
      if (k && k.startsWith(prefix) && k !== key) stale.push(k);
    }
    for (const k of stale) localStorage.removeItem(k);
    localStorage.setItem(key, JSON.stringify(pack));
  } catch {}
}

function resolveBaseUrl() {
  const custom = typeof globalThis !== 'undefined' ? globalThis.__TAILREMOTE_I18N_BASE__ : null;
  if (typeof custom === 'string' && custom.trim()) {
    return custom.trim().replace(/\/+$/, '');
  }
  return DEFAULT_CDN_BASE;
}

function resolveTimeoutMs() {
  const custom = typeof globalThis !== 'undefined' ? globalThis.__TAILREMOTE_I18N_TIMEOUT_MS__ : null;
  return Number.isFinite(custom) && custom > 0 ? custom : DEFAULT_FETCH_TIMEOUT_MS;
}

function fetchPack(lang) {
  if (typeof fetch !== 'function') return Promise.resolve(null);
  const existing = inFlight.get(lang);
  if (existing) return existing;
  const url = resolveBaseUrl() + '/' + encodeURIComponent(lang) + '.json?v=' + encodeURIComponent(I18N_VERSION);
  const controller = typeof AbortController === 'function' ? new AbortController() : null;
  let timer = null;
  const promise = (async () => {
    try {
      if (controller) {
        timer = setTimeout(() => controller.abort(), resolveTimeoutMs());
      }
      const res = await fetch(url, controller ? { signal: controller.signal } : undefined);
      if (!res || !res.ok) return null;
      return validatePack(await res.json());
    } catch {
      return null;
    } finally {
      if (timer !== null) clearTimeout(timer);
      inFlight.delete(lang);
    }
  })();
  inFlight.set(lang, promise);
  return promise;
}

function matchSupportedLanguage(raw) {
  if (!raw || typeof raw !== 'string') return null;
  const s = raw.trim();
  if (!s) return null;
  if (SUPPORTED_SET.has(s)) return s;
  const lower = s.toLowerCase();
  if (lower.startsWith('zh')) {
    if (lower.includes('hant') || lower.includes('tw') || lower.includes('hk') || lower.includes('mo')) {
      return 'zh-Hant';
    }
    return 'zh-Hans';
  }
  const base = lower.split(/[-_]/)[0];
  return SUPPORTED_SET.has(base) ? base : null;
}

export function normalizeLanguage(raw) {
  return matchSupportedLanguage(raw) ?? 'en';
}

export function detectBrowserLanguage() {
  if (typeof navigator === 'undefined') return 'en';
  const list = Array.isArray(navigator.languages) && navigator.languages.length
    ? navigator.languages
    : (navigator.language ? [navigator.language] : []);
  for (const raw of list) {
    const matched = matchSupportedLanguage(raw);
    if (matched) return matched;
  }
  return 'en';
}

currentLang = detectBrowserLanguage();
if (currentLang !== 'en') {
  const cached = readCachedPack(currentLang);
  if (cached) packs[currentLang] = cached;
}

export function t(key, vars) {
  const table = packs[currentLang];
  let text = LOCK_LABELS[currentLang]?.[key] ?? (table && table[key]) ?? (Object.prototype.hasOwnProperty.call(EN_DICT, key) ? EN_DICT[key] : key);
  if (vars) {
    for (const [k, v] of Object.entries(vars)) {
      text = text.replaceAll('{' + k + '}', String(v));
    }
  }
  return text;
}

const appliedText = new WeakMap();
const appliedTitle = new WeakMap();
const appliedPlaceholder = new WeakMap();
const appliedAria = new WeakMap();

export function applyDomI18n(root = document) {
  for (const el of root.querySelectorAll('[data-i18n]')) {
    if (appliedText.has(el) && el.textContent !== appliedText.get(el)) continue;
    const next = t(el.dataset.i18n);
    el.textContent = next;
    appliedText.set(el, next);
  }
  for (const el of root.querySelectorAll('[data-i18n-title]')) {
    if (appliedTitle.has(el) && el.title !== appliedTitle.get(el)) continue;
    const next = t(el.dataset.i18nTitle);
    el.title = next;
    appliedTitle.set(el, next);
  }
  for (const el of root.querySelectorAll('[data-i18n-placeholder]')) {
    if (appliedPlaceholder.has(el) && el.placeholder !== appliedPlaceholder.get(el)) continue;
    const next = t(el.dataset.i18nPlaceholder);
    el.placeholder = next;
    appliedPlaceholder.set(el, next);
  }
  for (const el of root.querySelectorAll('[data-i18n-aria]')) {
    const cur = typeof el.getAttribute === 'function' ? el.getAttribute('aria-label') : undefined;
    if (appliedAria.has(el) && cur !== undefined && cur !== appliedAria.get(el)) continue;
    const next = t(el.dataset.i18nAria);
    el.setAttribute('aria-label', next);
    appliedAria.set(el, next);
  }
}

export function getLanguage() {
  return currentLang;
}

export function onLanguageChange(fn) {
  listeners.add(fn);
  return () => listeners.delete(fn);
}

function notifyListeners(lang) {
  for (const fn of listeners) {
    try { fn(lang); } catch {}
  }
}

function applyDom(lang) {
  if (typeof document !== 'undefined') {
    document.documentElement.lang = lang;
    applyDomI18n(document);
  }
}

function applyTargetLanguage(next) {
  const prev = currentLang;
  currentLang = next;
  if (next === 'en') {
    applyDom('en');
    if (prev !== 'en') notifyListeners('en');
    return Promise.resolve(true);
  }
  if (!packs[next]) {
    const cached = readCachedPack(next);
    if (cached) packs[next] = cached;
  }
  if (packs[next]) {
    applyDom(next);
    if (prev !== next) notifyListeners(next);
    return Promise.resolve(true);
  }
  applyDom('en');
  if (prev !== next) notifyListeners(next);
  return fetchPack(next).then((pack) => {
    if (!pack) return false;
    packs[next] = pack;
    writeCachedPack(next, pack);
    if (currentLang !== next) return false;
    applyDom(next);
    notifyListeners(next);
    return true;
  });
}

export function setLocale(lang) {
  if (lang === null || lang === undefined || lang === '') {
    localeOverride = null;
    return applyTargetLanguage(detectBrowserLanguage());
  }
  localeOverride = normalizeLanguage(lang);
  return applyTargetLanguage(localeOverride);
}

export function initLanguage() {
  const apply = () => applyTargetLanguage(localeOverride || detectBrowserLanguage());
  const pending = apply();
  if (!languageListenerBound && typeof window !== 'undefined') {
    languageListenerBound = true;
    window.addEventListener('languagechange', () => {
      if (!localeOverride) apply();
    });
  }
  return pending;
}

export function localizeError(raw, code, status) {
  if (code === 'vdd-not-installed') {
    return "Virtual display isn't installed yet. Add it in TailRemote on Windows.";
  }
  if (code === 'reverse-control') {
    return 'Another device is already controlling this host.';
  }
  const msg = typeof raw === 'string' ? raw.trim() : '';
  if (!msg) return status ? `Request failed (${status}).` : 'File upload failed.';
  return msg;
}

export function localizeUnexpectedResponse(status) {
  return `Host returned an unexpected response (${status}).`;
}
