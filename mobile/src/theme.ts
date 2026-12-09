import { StyleSheet } from 'react-native';

import { isRTL } from './i18n';

// Same "ink & seal" identity as the website.
export const colors = {
  ink: '#0f2a30', inkSoft: '#1b4a52', petrol: '#1f6b73', gold: '#c9a15a', goldLight: '#e2c98f',
  terracotta: '#9e4a3c', sand: '#f1e8d8', paper: '#faf7f1', text: '#1d2b2e', muted: '#5b6b6e',
  line: 'rgba(15, 42, 48, 0.12)', white: '#ffffff', danger: '#a33a2c', success: '#1f6b73',
};

export const dir = () => ({ textAlign: (isRTL() ? 'right' : 'left') as 'right' | 'left',
  writingDirection: (isRTL() ? 'rtl' : 'ltr') as 'rtl' | 'ltr' });
// phone numbers, e-mails, codes, sums: always left-to-right, aligned with the surrounding language
export const ltrValue = () => ({ writingDirection: 'ltr' as const, textAlign: (isRTL() ? 'right' : 'left') as 'right' | 'left' });
export const row = () => ({ flexDirection: (isRTL() ? 'row-reverse' : 'row') as 'row' | 'row-reverse' });

export const ui = StyleSheet.create({
  screen: { flex: 1, backgroundColor: colors.paper },
  content: { padding: 16, paddingBottom: 32, gap: 12 },
  card: {
    backgroundColor: colors.white, borderRadius: 14, padding: 16, gap: 8,
    shadowColor: colors.ink, shadowOpacity: 0.12, shadowRadius: 18, shadowOffset: { width: 0, height: 8 }, elevation: 4,
  },
  h1: { fontSize: 22, fontWeight: '700', color: colors.ink },
  h2: { fontSize: 17, fontWeight: '700', color: colors.ink },
  text: { fontSize: 15, color: colors.text },
  muted: { fontSize: 13, color: colors.muted },
  label: { fontSize: 13, color: colors.muted, marginBottom: 4 },
  input: {
    borderWidth: 1, borderColor: colors.line, borderRadius: 10, paddingHorizontal: 12, paddingVertical: 10,
    fontSize: 16, color: colors.text, backgroundColor: colors.white,
  },
  primary: { backgroundColor: colors.terracotta, borderRadius: 12, paddingVertical: 14, alignItems: 'center' },
  primaryText: { color: colors.white, fontSize: 16, fontWeight: '700' },
  secondary: { borderWidth: 1, borderColor: colors.petrol, borderRadius: 12, paddingVertical: 12, alignItems: 'center' },
  secondaryText: { color: colors.petrol, fontSize: 15, fontWeight: '600' },
  link: { color: colors.petrol, fontSize: 14, fontWeight: '600', paddingVertical: 6 },
  error: { color: colors.danger, fontSize: 14 },
  chip: { borderRadius: 999, paddingHorizontal: 12, paddingVertical: 6, borderWidth: 1, borderColor: colors.line, backgroundColor: colors.white },
  chipOn: { backgroundColor: colors.petrol, borderColor: colors.petrol },
});
