// Default backend URL.
//
// Your iPhone and this Mac must be on the SAME Wi-Fi network. The phone cannot
// reach "localhost" — that means the phone itself — so we point at the Mac's
// LAN IP. This value was detected as your Mac's IP when the app was generated;
// if your network changes, edit it here or change it in-app via the gear icon.
//
// The IPA backend listens on port 8003 (see docker-compose.yml).
export const DEFAULT_API_BASE_URL = 'http://REDACTED-LAN-IP:8003';

// Storage key for the user-overridable API URL.
export const API_URL_STORAGE_KEY = 'ipa.apiBaseUrl';
