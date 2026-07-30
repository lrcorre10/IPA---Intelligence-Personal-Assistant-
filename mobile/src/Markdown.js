// Tiny, dependency-free markdown renderer for assistant replies.
// Supports: fenced ```code blocks```, `inline code`, **bold**, and `- ` bullets.
// Anything fancier renders as plain text — deliberately small and robust.
import { Text, View, StyleSheet } from 'react-native';
import { colors } from './theme';

// Split a line into an array of <Text> spans handling **bold** and `code`.
function renderInline(line, keyBase) {
  const parts = [];
  // Alternating split on **bold** and `code`.
  const regex = /(\*\*[^*]+\*\*|`[^`]+`)/g;
  let last = 0;
  let m;
  let i = 0;
  while ((m = regex.exec(line)) !== null) {
    if (m.index > last) parts.push(<Text key={`${keyBase}-t${i++}`}>{line.slice(last, m.index)}</Text>);
    const tok = m[0];
    if (tok.startsWith('**')) {
      parts.push(
        <Text key={`${keyBase}-b${i++}`} style={styles.bold}>
          {tok.slice(2, -2)}
        </Text>,
      );
    } else {
      parts.push(
        <Text key={`${keyBase}-c${i++}`} style={styles.inlineCode}>
          {tok.slice(1, -1)}
        </Text>,
      );
    }
    last = m.index + tok.length;
  }
  if (last < line.length) parts.push(<Text key={`${keyBase}-t${i++}`}>{line.slice(last)}</Text>);
  return parts;
}

export default function Markdown({ text, style }) {
  const blocks = [];
  const lines = (text ?? '').split('\n');
  let inFence = false;
  let fenceBuf = [];
  let key = 0;

  const flushFence = () => {
    blocks.push(
      <View key={`f${key++}`} style={styles.codeBlock}>
        <Text style={styles.codeText}>{fenceBuf.join('\n')}</Text>
      </View>,
    );
    fenceBuf = [];
  };

  for (const line of lines) {
    if (line.trim().startsWith('```')) {
      if (inFence) {
        flushFence();
        inFence = false;
      } else {
        inFence = true;
      }
      continue;
    }
    if (inFence) {
      fenceBuf.push(line);
      continue;
    }
    if (line.trim() === '') {
      blocks.push(<View key={`s${key++}`} style={styles.spacer} />);
      continue;
    }
    const bullet = /^\s*[-*]\s+(.*)$/.exec(line);
    if (bullet) {
      blocks.push(
        <View key={`b${key++}`} style={styles.bulletRow}>
          <Text style={[styles.para, style]}>• </Text>
          <Text style={[styles.para, style, { flex: 1 }]}>{renderInline(bullet[1], `b${key}`)}</Text>
        </View>,
      );
      continue;
    }
    blocks.push(
      <Text key={`p${key++}`} style={[styles.para, style]}>
        {renderInline(line, `p${key}`)}
      </Text>,
    );
  }
  if (inFence && fenceBuf.length) flushFence();

  return <View>{blocks}</View>;
}

const styles = StyleSheet.create({
  para: { color: colors.text, fontSize: 16, lineHeight: 22 },
  bold: { fontWeight: '700', color: colors.title },
  inlineCode: {
    fontFamily: 'Courier',
    color: colors.codeText,
    fontSize: 14,
  },
  codeBlock: {
    backgroundColor: colors.code,
    borderRadius: 10,
    padding: 12,
    marginVertical: 4,
  },
  codeText: { fontFamily: 'Courier', color: colors.codeText, fontSize: 13, lineHeight: 19 },
  bulletRow: { flexDirection: 'row', paddingRight: 8 },
  spacer: { height: 8 },
});
