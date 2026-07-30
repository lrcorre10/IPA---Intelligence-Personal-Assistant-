import { useEffect, useMemo, useRef, useState, useCallback } from 'react';
import {
  ActivityIndicator,
  Alert,
  FlatList,
  KeyboardAvoidingView,
  Modal,
  Platform,
  Pressable,
  StyleSheet,
  Text,
  TextInput,
  View,
} from 'react-native';
import { SafeAreaProvider, SafeAreaView } from 'react-native-safe-area-context';
import { StatusBar } from 'expo-status-bar';
import { Ionicons } from '@expo/vector-icons';
import * as Haptics from 'expo-haptics';
import * as Clipboard from 'expo-clipboard';

import { DEFAULT_API_BASE_URL } from './config';
import { colors } from './src/theme';
import { sendChat, checkHealth, blockingReason } from './src/api';
import {
  loadConversations,
  saveConversations,
  loadApiUrl,
  saveApiUrl,
  titleFrom,
  newId,
} from './src/storage';
import Markdown from './src/Markdown';

const SUGGESTIONS = [
  'What can you help me with?',
  'Summarize the OWASP LLM Top 10.',
  'Draft a polite out-of-office email.',
  'Explain vector databases simply.',
];

const freshConversation = () => ({
  id: newId(),
  title: 'New chat',
  messages: [],
  updatedAt: Date.now(),
});

function Chat() {
  const [apiBaseUrl, setApiBaseUrl] = useState(DEFAULT_API_BASE_URL);
  const [conversations, setConversations] = useState([freshConversation()]);
  const [activeId, setActiveId] = useState(null);
  const [input, setInput] = useState('');
  const [sending, setSending] = useState(false);
  const [health, setHealth] = useState('checking');
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [draftUrl, setDraftUrl] = useState(DEFAULT_API_BASE_URL);
  const [reveal, setReveal] = useState({ id: null, shown: 0 });

  const listRef = useRef(null);
  const revealTimer = useRef(null);
  const hydrated = useRef(false);

  // --- Hydrate from storage on mount --------------------------------------
  useEffect(() => {
    (async () => {
      const url = await loadApiUrl(DEFAULT_API_BASE_URL);
      setApiBaseUrl(url);
      setDraftUrl(url);
      const saved = await loadConversations();
      if (saved.length) {
        setConversations(saved);
        setActiveId(saved[0].id);
      } else {
        setActiveId((c) => c); // keep the initial fresh conversation
      }
      hydrated.current = true;
    })();
    return () => clearTimeout(revealTimer.current);
  }, []);

  // Ensure there is always an active conversation.
  useEffect(() => {
    if (activeId == null && conversations.length) setActiveId(conversations[0].id);
  }, [activeId, conversations]);

  // Persist whenever conversations change (after initial hydration).
  useEffect(() => {
    if (hydrated.current) saveConversations(conversations);
  }, [conversations]);

  // --- Health ping ---------------------------------------------------------
  const refreshHealth = useCallback(async (url) => {
    setHealth('checking');
    try {
      await checkHealth(url);
      setHealth('ok');
    } catch {
      setHealth('down');
    }
  }, []);
  useEffect(() => {
    refreshHealth(apiBaseUrl);
  }, [apiBaseUrl, refreshHealth]);

  const active = useMemo(
    () => conversations.find((c) => c.id === activeId) ?? conversations[0],
    [conversations, activeId],
  );
  const messages = active?.messages ?? [];

  const scrollToEnd = () =>
    requestAnimationFrame(() => listRef.current?.scrollToEnd({ animated: true }));

  const patchActive = useCallback(
    (mutator) => {
      setConversations((prev) =>
        prev.map((c) => {
          if (c.id !== (activeId ?? prev[0]?.id)) return c;
          const nextMessages = mutator(c.messages);
          return { ...c, messages: nextMessages, title: titleFrom(nextMessages), updatedAt: Date.now() };
        }),
      );
    },
    [activeId],
  );

  // Typewriter reveal for a freshly-received assistant answer.
  const startReveal = (id, len) => {
    clearTimeout(revealTimer.current);
    if (len < 40) {
      setReveal({ id: null, shown: 0 });
      return;
    }
    const step = Math.max(2, Math.ceil(len / 90));
    const tick = (shown) => {
      const next = Math.min(len, shown + step);
      setReveal({ id, shown: next });
      scrollToEnd();
      if (next < len) revealTimer.current = setTimeout(() => tick(next), 16);
      else setReveal({ id: null, shown: 0 });
    };
    setReveal({ id, shown: 0 });
    revealTimer.current = setTimeout(() => tick(0), 16);
  };

  const handleSend = async (textArg) => {
    const text = (textArg ?? input).trim();
    if (!text || sending) return;

    const userMsg = { id: newId(), role: 'user', text };
    patchActive((m) => [...m, userMsg]);
    setInput('');
    setSending(true);
    scrollToEnd();
    Haptics.impactAsync(Haptics.ImpactFeedbackStyle.Light).catch(() => {});

    try {
      const data = await sendChat(apiBaseUrl, text);
      const reason = blockingReason(data.verdicts);
      const answer = data.answer ?? '(empty response)';
      const id = newId();
      patchActive((m) => [
        ...m,
        {
          id,
          role: 'assistant',
          text: answer,
          blocked: !!data.blocked,
          route: data.route ?? null,
          reason,
        },
      ]);
      if (!data.blocked) startReveal(id, answer.length);
      if (health !== 'ok') setHealth('ok');
      Haptics.notificationAsync(
        data.blocked ? Haptics.NotificationFeedbackType.Warning : Haptics.NotificationFeedbackType.Success,
      ).catch(() => {});
    } catch (err) {
      patchActive((m) => [...m, { id: newId(), role: 'assistant', text: err.message, error: true }]);
      refreshHealth(apiBaseUrl);
      Haptics.notificationAsync(Haptics.NotificationFeedbackType.Error).catch(() => {});
    } finally {
      setSending(false);
      scrollToEnd();
    }
  };

  const copyMessage = async (text) => {
    await Clipboard.setStringAsync(text);
    Haptics.impactAsync(Haptics.ImpactFeedbackStyle.Medium).catch(() => {});
    Alert.alert('Copied', 'Message copied to clipboard.');
  };

  const startNewChat = () => {
    const conv = freshConversation();
    setConversations((prev) => [conv, ...prev]);
    setActiveId(conv.id);
    setDrawerOpen(false);
    setInput('');
  };

  const switchTo = (id) => {
    setActiveId(id);
    setDrawerOpen(false);
  };

  const deleteConversation = (id) => {
    setConversations((prev) => {
      const remaining = prev.filter((c) => c.id !== id);
      const next = remaining.length ? remaining : [freshConversation()];
      if (id === activeId) setActiveId(next[0].id);
      return next;
    });
  };

  const saveSettings = async () => {
    const url = draftUrl.trim();
    if (url) {
      setApiBaseUrl(url);
      await saveApiUrl(url);
    }
    setSettingsOpen(false);
  };

  // --- Rendering -----------------------------------------------------------
  const renderItem = ({ item }) => {
    const isUser = item.role === 'user';
    const displayText =
      reveal.id === item.id ? item.text.slice(0, reveal.shown) : item.text;
    return (
      <Pressable
        onLongPress={() => !isUser && copyMessage(item.text)}
        delayLongPress={300}
        style={[styles.row, isUser ? styles.rowUser : styles.rowAssistant]}
      >
        <View
          style={[
            styles.bubble,
            isUser
              ? styles.bubbleUser
              : item.error
                ? styles.bubbleError
                : item.blocked
                  ? styles.bubbleBlocked
                  : styles.bubbleAssistant,
          ]}
        >
          {item.blocked && (
            <View style={styles.tagRow}>
              <Ionicons name="shield-checkmark" size={13} color={colors.blockText} />
              <Text style={styles.tag}> Blocked by guardrails</Text>
            </View>
          )}
          {item.error && (
            <View style={styles.tagRow}>
              <Ionicons name="warning" size={13} color={colors.warn} />
              <Text style={styles.tag}> Connection issue</Text>
            </View>
          )}
          {isUser ? (
            <Text style={[styles.bubbleText, styles.bubbleTextUser]}>{displayText}</Text>
          ) : (
            <Markdown text={displayText} />
          )}
          {item.reason ? <Text style={styles.reason}>Reason: {item.reason}</Text> : null}
          {item.route && !item.blocked ? (
            <Text style={styles.meta}>routed → {item.route}</Text>
          ) : null}
        </View>
      </Pressable>
    );
  };

  const healthColor = health === 'ok' ? colors.ok : health === 'down' ? colors.danger : colors.warn;
  const healthLabel = health === 'ok' ? 'Connected' : health === 'down' ? 'Offline' : 'Connecting…';
  const showEmptyState = messages.length === 0;
  const orderedConvos = useMemo(
    () => [...conversations].sort((a, b) => b.updatedAt - a.updatedAt),
    [conversations],
  );

  return (
    <SafeAreaView style={styles.safe} edges={['top', 'bottom']}>
      <StatusBar style="light" />

      {/* Header */}
      <View style={styles.header}>
        <Pressable onPress={() => setDrawerOpen(true)} hitSlop={12} style={styles.headerBtn}>
          <Ionicons name="menu" size={26} color={colors.text} />
        </Pressable>
        <View style={{ flex: 1, alignItems: 'center' }}>
          <Text style={styles.title}>IPA</Text>
          <View style={styles.statusRow}>
            <View style={[styles.dot, { backgroundColor: healthColor }]} />
            <Text style={styles.statusText}>{healthLabel}</Text>
          </View>
        </View>
        <Pressable onPress={startNewChat} hitSlop={12} style={styles.headerBtn}>
          <Ionicons name="create-outline" size={24} color={colors.text} />
        </Pressable>
      </View>

      <KeyboardAvoidingView style={{ flex: 1 }} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
        {showEmptyState ? (
          <View style={styles.empty}>
            <Ionicons name="sparkles" size={40} color={colors.primary} />
            <Text style={styles.emptyTitle}>Ask IPA anything</Text>
            <Text style={styles.emptySub}>
              Every reply passes through three guardrail layers before it reaches you.
            </Text>
            <View style={styles.chips}>
              {SUGGESTIONS.map((s) => (
                <Pressable key={s} style={styles.chip} onPress={() => handleSend(s)}>
                  <Text style={styles.chipText}>{s}</Text>
                </Pressable>
              ))}
            </View>
          </View>
        ) : (
          <FlatList
            ref={listRef}
            data={messages}
            keyExtractor={(m) => m.id}
            renderItem={renderItem}
            contentContainerStyle={styles.list}
            onContentSizeChange={scrollToEnd}
            keyboardShouldPersistTaps="handled"
          />
        )}

        {sending && (
          <View style={styles.typing}>
            <ActivityIndicator size="small" color={colors.primary} />
            <Text style={styles.typingText}>IPA is thinking…</Text>
          </View>
        )}

        <View style={styles.composer}>
          <TextInput
            style={styles.input}
            value={input}
            onChangeText={setInput}
            placeholder="Message IPA…"
            placeholderTextColor={colors.textDim}
            multiline
            editable={!sending}
          />
          <Pressable
            onPress={() => handleSend()}
            disabled={sending || !input.trim()}
            style={[styles.sendBtn, (sending || !input.trim()) && styles.sendBtnDisabled]}
          >
            <Ionicons name="arrow-up" size={22} color="#fff" />
          </Pressable>
        </View>
      </KeyboardAvoidingView>

      {/* Conversations drawer */}
      <Modal visible={drawerOpen} animationType="slide" transparent onRequestClose={() => setDrawerOpen(false)}>
        <Pressable style={styles.drawerBackdrop} onPress={() => setDrawerOpen(false)}>
          <Pressable style={styles.drawer} onPress={() => {}}>
            <View style={styles.drawerHeader}>
              <Text style={styles.drawerTitle}>Conversations</Text>
              <Pressable onPress={startNewChat} hitSlop={10}>
                <Ionicons name="add-circle" size={28} color={colors.primary} />
              </Pressable>
            </View>
            <FlatList
              data={orderedConvos}
              keyExtractor={(c) => c.id}
              renderItem={({ item }) => (
                <Pressable
                  style={[styles.convRow, item.id === activeId && styles.convRowActive]}
                  onPress={() => switchTo(item.id)}
                >
                  <Ionicons
                    name="chatbubble-ellipses-outline"
                    size={18}
                    color={item.id === activeId ? colors.primary : colors.textDim}
                  />
                  <Text numberOfLines={1} style={styles.convTitle}>
                    {item.title || 'New chat'}
                  </Text>
                  <Pressable
                    hitSlop={10}
                    onPress={() =>
                      Alert.alert('Delete conversation?', item.title, [
                        { text: 'Cancel', style: 'cancel' },
                        { text: 'Delete', style: 'destructive', onPress: () => deleteConversation(item.id) },
                      ])
                    }
                  >
                    <Ionicons name="trash-outline" size={18} color={colors.textFaint} />
                  </Pressable>
                </Pressable>
              )}
              ListEmptyComponent={<Text style={styles.emptySub}>No conversations yet.</Text>}
            />
            <Pressable style={styles.settingsRow} onPress={() => { setDrawerOpen(false); setDraftUrl(apiBaseUrl); setSettingsOpen(true); }}>
              <Ionicons name="settings-outline" size={18} color={colors.textDim} />
              <Text style={styles.settingsText}>Backend settings</Text>
            </Pressable>
          </Pressable>
        </Pressable>
      </Modal>

      {/* Settings modal */}
      <Modal visible={settingsOpen} animationType="slide" transparent onRequestClose={() => setSettingsOpen(false)}>
        <View style={styles.modalBackdrop}>
          <View style={styles.modalCard}>
            <Text style={styles.modalTitle}>Backend URL</Text>
            <Text style={styles.modalHint}>
              Your iPhone and your Mac must be on the same Wi-Fi. Use the Mac's LAN IP, not localhost.
            </Text>
            <TextInput
              style={styles.modalInput}
              value={draftUrl}
              onChangeText={setDraftUrl}
              autoCapitalize="none"
              autoCorrect={false}
              keyboardType="url"
              placeholder="http://REDACTED-LAN-IP:8003"
              placeholderTextColor={colors.textDim}
            />
            <View style={styles.modalButtons}>
              <Pressable onPress={() => setSettingsOpen(false)} style={[styles.modalBtn, styles.modalBtnGhost]}>
                <Text style={styles.modalBtnGhostText}>Cancel</Text>
              </Pressable>
              <Pressable onPress={saveSettings} style={[styles.modalBtn, styles.modalBtnPrimary]}>
                <Text style={styles.modalBtnPrimaryText}>Save</Text>
              </Pressable>
            </View>
          </View>
        </View>
      </Modal>
    </SafeAreaView>
  );
}

export default function App() {
  return (
    <SafeAreaProvider>
      <Chat />
    </SafeAreaProvider>
  );
}

const styles = StyleSheet.create({
  safe: { flex: 1, backgroundColor: colors.bg },
  header: {
    flexDirection: 'row',
    alignItems: 'center',
    paddingHorizontal: 12,
    paddingVertical: 10,
    backgroundColor: colors.surface,
    borderBottomWidth: StyleSheet.hairlineWidth,
    borderBottomColor: colors.border,
  },
  headerBtn: { padding: 4 },
  title: { color: colors.title, fontSize: 20, fontWeight: '700', letterSpacing: 1 },
  statusRow: { flexDirection: 'row', alignItems: 'center', marginTop: 1 },
  dot: { width: 7, height: 7, borderRadius: 4, marginRight: 5 },
  statusText: { color: colors.textDim, fontSize: 11 },

  empty: { flex: 1, alignItems: 'center', justifyContent: 'center', padding: 28 },
  emptyTitle: { color: colors.title, fontSize: 22, fontWeight: '700', marginTop: 14 },
  emptySub: { color: colors.textDim, fontSize: 14, textAlign: 'center', marginTop: 8, lineHeight: 20 },
  chips: { marginTop: 26, width: '100%', gap: 10 },
  chip: {
    backgroundColor: colors.surface,
    borderRadius: 14,
    paddingVertical: 14,
    paddingHorizontal: 16,
    borderWidth: StyleSheet.hairlineWidth,
    borderColor: colors.border,
  },
  chipText: { color: colors.text, fontSize: 15 },

  list: { padding: 16, paddingBottom: 8 },
  row: { marginVertical: 5, flexDirection: 'row' },
  rowUser: { justifyContent: 'flex-end' },
  rowAssistant: { justifyContent: 'flex-start' },
  bubble: { maxWidth: '84%', paddingHorizontal: 14, paddingVertical: 10, borderRadius: 18 },
  bubbleUser: { backgroundColor: colors.primary, borderBottomRightRadius: 4 },
  bubbleAssistant: { backgroundColor: colors.surface, borderBottomLeftRadius: 4 },
  bubbleBlocked: { backgroundColor: colors.blockBg, borderBottomLeftRadius: 4 },
  bubbleError: { backgroundColor: colors.errorBg, borderBottomLeftRadius: 4 },
  bubbleText: { color: colors.text, fontSize: 16, lineHeight: 22 },
  bubbleTextUser: { color: '#ffffff' },
  tagRow: { flexDirection: 'row', alignItems: 'center', marginBottom: 4 },
  tag: { color: colors.blockText, fontSize: 12, fontWeight: '600' },
  reason: { color: '#fcd34d', fontSize: 12, marginTop: 6, fontStyle: 'italic' },
  meta: { color: colors.textFaint, fontSize: 11, marginTop: 6 },

  typing: { flexDirection: 'row', alignItems: 'center', paddingHorizontal: 20, paddingBottom: 6 },
  typingText: { color: colors.textDim, fontSize: 13, marginLeft: 8 },

  composer: {
    flexDirection: 'row',
    alignItems: 'flex-end',
    paddingHorizontal: 12,
    paddingVertical: 10,
    backgroundColor: colors.surface,
    borderTopWidth: StyleSheet.hairlineWidth,
    borderTopColor: colors.border,
  },
  input: {
    flex: 1,
    color: colors.text,
    fontSize: 16,
    maxHeight: 120,
    paddingHorizontal: 14,
    paddingTop: 10,
    paddingBottom: 10,
    backgroundColor: colors.bg,
    borderRadius: 20,
    marginRight: 8,
  },
  sendBtn: {
    width: 40,
    height: 40,
    borderRadius: 20,
    backgroundColor: colors.primary,
    alignItems: 'center',
    justifyContent: 'center',
  },
  sendBtnDisabled: { backgroundColor: '#475569' },

  drawerBackdrop: { flex: 1, backgroundColor: 'rgba(0,0,0,0.5)', flexDirection: 'row' },
  drawer: { width: '80%', backgroundColor: colors.surfaceAlt, paddingTop: 60, paddingHorizontal: 16, paddingBottom: 20 },
  drawerHeader: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', marginBottom: 14 },
  drawerTitle: { color: colors.title, fontSize: 18, fontWeight: '700' },
  convRow: {
    flexDirection: 'row',
    alignItems: 'center',
    paddingVertical: 13,
    paddingHorizontal: 10,
    borderRadius: 10,
    gap: 10,
  },
  convRowActive: { backgroundColor: colors.surface },
  convTitle: { flex: 1, color: colors.text, fontSize: 15 },
  settingsRow: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 10,
    paddingVertical: 14,
    marginTop: 8,
    borderTopWidth: StyleSheet.hairlineWidth,
    borderTopColor: colors.border,
  },
  settingsText: { color: colors.textDim, fontSize: 15 },

  modalBackdrop: { flex: 1, backgroundColor: 'rgba(0,0,0,0.5)', justifyContent: 'flex-end' },
  modalCard: { backgroundColor: colors.surface, padding: 24, borderTopLeftRadius: 20, borderTopRightRadius: 20 },
  modalTitle: { color: colors.title, fontSize: 18, fontWeight: '700', marginBottom: 6 },
  modalHint: { color: colors.textDim, fontSize: 13, marginBottom: 14, lineHeight: 18 },
  modalInput: {
    color: colors.text,
    fontSize: 16,
    backgroundColor: colors.bg,
    borderRadius: 12,
    paddingHorizontal: 14,
    paddingVertical: 12,
    marginBottom: 18,
  },
  modalButtons: { flexDirection: 'row', justifyContent: 'flex-end' },
  modalBtn: { paddingHorizontal: 20, paddingVertical: 11, borderRadius: 12, marginLeft: 10 },
  modalBtnGhost: { backgroundColor: colors.border },
  modalBtnGhostText: { color: colors.text, fontWeight: '600' },
  modalBtnPrimary: { backgroundColor: colors.primary },
  modalBtnPrimaryText: { color: '#fff', fontWeight: '700' },
});
