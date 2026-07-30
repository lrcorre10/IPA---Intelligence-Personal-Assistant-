// Local persistence for conversations and settings (AsyncStorage-backed).
import AsyncStorage from '@react-native-async-storage/async-storage';

const CONVOS_KEY = 'ipa.conversations.v1';
const API_URL_KEY = 'ipa.apiBaseUrl';

let _seq = 0;
export const newId = () => `${Date.now().toString(36)}-${(_seq++).toString(36)}`;

/** Load all conversations (most-recent first). Returns [] on first run/errors. */
export async function loadConversations() {
  try {
    const raw = await AsyncStorage.getItem(CONVOS_KEY);
    if (!raw) return [];
    const parsed = JSON.parse(raw);
    return Array.isArray(parsed) ? parsed : [];
  } catch {
    return [];
  }
}

/** Persist the full conversation list. Fire-and-forget from the caller's view. */
export async function saveConversations(convos) {
  try {
    await AsyncStorage.setItem(CONVOS_KEY, JSON.stringify(convos));
  } catch {}
}

export async function loadApiUrl(fallback) {
  try {
    const saved = await AsyncStorage.getItem(API_URL_KEY);
    return saved || fallback;
  } catch {
    return fallback;
  }
}

export async function saveApiUrl(url) {
  try {
    await AsyncStorage.setItem(API_URL_KEY, url);
  } catch {}
}

/** Derive a short conversation title from its first user message. */
export function titleFrom(messages) {
  const firstUser = messages.find((m) => m.role === 'user');
  if (!firstUser) return 'New chat';
  const t = firstUser.text.trim().replace(/\s+/g, ' ');
  return t.length > 34 ? `${t.slice(0, 34)}…` : t;
}
